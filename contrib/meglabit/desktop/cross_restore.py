"""Disposable Linux and Wine x64 regtest wallet recovery drill. Pass extracted package directories."""
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from decimal import Decimal

linux, windows = [Path(p).resolve(strict=True) for p in sys.argv[1:]]
if not __debug__ or not os.environ.get("WINEPREFIX"):
    raise RuntimeError("Use assertions and a disposable Wine prefix")
os.umask(0o077)
ports = set()


def port():
    while True:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            n = s.getsockname()[1]
            if n not in ports:
                ports.add(n)
                return str(n)


class Node:
    def __init__(self, path, win=False, listen=False):
        self.path = path
        path.mkdir()
        self.win = win
        self.endpoint = "127.0.0.1:" + port()
        self.args = ["-regtest", "-datadir=" + self.native(path), "-rpcport=" + port()]
        self.options = ["-bind=" + self.endpoint] if listen else ["-listen=0"]

    def native(self, path):
        return "Z:" + str(path).replace("/", "\\") if self.win else str(path)

    def command(self, name):
        if self.win:
            return ["/usr/lib/wine/wine64", str(windows/(name + ".exe"))] + self.args
        return [str(linux/name)] + self.args

    def rpc(self, method, *args, error=None):
        result = subprocess.run(self.command("meglabit-cli") + ["-rpcwait", "-stdin", method],
                                input="".join(str(a)+"\n" for a in args),
                                text=True, capture_output=True, timeout=40)
        if error is not None:
            assert result.returncode and f"error code: {error}\n" in result.stderr, method
            return
        if result.returncode:
            raise RuntimeError(method, result.stderr.splitlines()[:1])
        try:
            return json.loads(result.stdout, parse_float=Decimal)
        except ValueError:
            return result.stdout.strip()

    def wait(self, condition):
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError("Node stopped", self.path.name)
            if condition():
                return
            time.sleep(.25)
        raise TimeoutError(self.path.name)

    def __enter__(self):
        self.process = subprocess.Popen(self.command("meglabitd") + self.options + [
            "-connect=0", "-dnsseed=0", "-listenonion=0", "-discover=0",
            "-rpcbind=127.0.0.1", "-rpcallowip=127.0.0.1"], stdout=subprocess.DEVNULL)
        try:
            self.wait(lambda: (self.path/"regtest/.cookie").exists())
            assert self.rpc("getblockchaininfo")["chain"] == "regtest"
            return self
        except BaseException:
            self.kill()
            raise

    def kill(self):
        if self.process.poll() is None:
            self.process.kill()
            self.process.wait()

    def __exit__(self, *_):
        try:
            self.rpc("stop")
            assert self.process.wait(timeout=60) == 0
        finally:
            self.kill()


def exercise(root, win):
    root.mkdir()
    original = secrets.token_hex(32)
    secret = secrets.token_hex(32)
    backup = root/"encrypted.dat"
    with Node(root/"peer", listen=True) as peer:
        payout = peer.rpc("getnewaddress")
        with Node(root/"source", win) as source:
            source.rpc("encryptwallet", original)
            assert source.rpc("getwalletinfo")["unlocked_until"] == 0
            address = source.rpc("getnewaddress")
            prior = root/"prior.dat"
            source.rpc("backupwallet", source.native(prior))
            source.rpc("walletpassphrasechange", original, secret)
            source.rpc("backupwallet", source.native(backup))
        # A password change cannot revoke an earlier copy of a spending key.
        old = Node(root/"prior", win)
        old_folder = old.path/"regtest/wallets"
        old_folder.mkdir(parents=True)
        shutil.copyfile(prior, old_folder/"wallet.dat")
        challenge = secrets.token_hex(16)
        with old:
            old.rpc("walletpassphrase", secret, 30, error=-14)
            old.rpc("walletpassphrase", original, 30)
            signature = old.rpc("signmessage", address, challenge)
            assert peer.rpc("verifymessage", address, signature, challenge) is True
        print(root.name, "prior backup still signs with prior passphrase", flush=True)
        print(root.name, "encrypted backup created", flush=True)
        peer.rpc("generatetoaddress", 1, address)
        peer.rpc("generatetoaddress", 100, payout)
        target = Node(root/"target", not win)
        folder = target.path/"regtest/wallets"
        folder.mkdir(parents=True)
        shutil.copyfile(backup, folder/"wallet.dat")
        with target:
            target.rpc("addnode", peer.endpoint, "onetry")
            target.wait(lambda: target.rpc("getbalance") == 25)
            target.rpc("walletpassphrase", original, 30, error=-14)
            target.rpc("walletpassphrase", secret, 3)
            assert target.rpc("getwalletinfo")["unlocked_until"] > 0
            target.wait(lambda: target.rpc("getwalletinfo")["unlocked_until"] == 0)
            print(root.name, "new backup rejected prior passphrase and timed lock passed", flush=True)
            target.rpc("sendtoaddress", payout, "1.00000001", error=-13)
            target.rpc("walletpassphrase", secret, 60)
            tx = target.rpc("sendtoaddress", payout, "1.00000001")
            target.rpc("walletlock")
            peer.wait(lambda: tx in peer.rpc("getrawmempool"))
            tip = peer.rpc("generatetoaddress", 1, payout)[0]
            target.wait(lambda: target.rpc("getbestblockhash") == tip)
            assert peer.rpc("gettransaction", tx)["amount"] == Decimal("1.00000001")
        target.options.append("-reindex")
        with target:
            target.wait(lambda: target.rpc("getbestblockhash") == tip)
            scan = target.rpc("rescanblockchain", 0, 102)
            assert scan == {"start_height": 0, "stop_height": 102}, scan
            print(root.name, "reindex and full rescan passed", flush=True)
            info = target.rpc("getwalletinfo")
            assert info["unlocked_until"] == 0
            payment = target.rpc("gettransaction", tx)
            assert payment["confirmations"] == 1 and payment["fee"] < 0
            assert info["balance"] == Decimal("23.99999999") + payment["fee"]
            print(root.name, "PASS", info["walletversion"], tx, info["balance"], flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        exercise(Path(tmp)/"Linux-to-Wine", False)
        exercise(Path(tmp)/"Wine-to-Linux", True)
