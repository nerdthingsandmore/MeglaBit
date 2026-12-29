"""Exercise extracted x64 binaries. On Linux use an isolated Wine prefix under Xvfb."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from decimal import Decimal

folder = Path(sys.argv[1]).resolve(strict=True)
wine = [] if os.name == 'nt' else [os.environ.get('WINE64', '/usr/lib/wine/wine64')]
if wine and not os.environ.get('WINEPREFIX'):
    raise RuntimeError('Set a disposable WINEPREFIX')
os.environ['WINEDEBUG'] = '-all'


def windows_path(path):
    return str(path) if not wine else 'Z:' + str(path).replace('/', chr(92))


def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


class Node:
    process = None

    def __init__(self, root, name, extra):
        self.dir = root / name
        self.dir.mkdir()
        self.common = ['-regtest', '-datadir='+windows_path(self.dir), '-rpcport='+str(port())]
        self.command = wine + [str(folder/name)] + self.common + [
            '-server=1', '-rpcbind=127.0.0.1', '-rpcallowip=127.0.0.1', '-connect=0',
            '-discover=0', '-listenonion=0', '-dnsseed=0'] + extra

    def rpc(self, *args):
        cmd = wine + [str(folder/'meglabit-cli.exe')] + self.common + list(map(str, args))
        result = subprocess.run(cmd, capture_output=True, timeout=30, text=True, check=True)
        value = result.stdout.strip()
        try:
            return json.loads(value, parse_float=Decimal)
        except ValueError:
            return value

    def wait(self, condition):
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError('unexpected exit', self.process.returncode)
            try:
                if condition():
                    return
            except subprocess.CalledProcessError:
                pass
            time.sleep(.3)
        raise TimeoutError(self.dir.name)

    def start(self):
        with (self.dir/'process.log').open('a') as log:
            self.process = subprocess.Popen(self.command, stdout=log, stderr=log)
        self.wait(lambda: (self.dir/'regtest/.cookie').exists() and
                  self.rpc('getblockchaininfo')['chain'] == 'regtest')
        assert self.rpc('getblockhash', 0) == '7a6e4d7e0a7c97071c2ca945dc5a9be1e8f476171eabdd819b2af84ba1636c39'

    def close(self):
        if self.process is None or self.process.poll() is not None:
            return
        try:
            self.rpc('stop')
            if self.process.wait(timeout=60) != 0:
                raise RuntimeError('shutdown failed')
        finally:
            if self.process.poll() is None:
                self.process.kill()
                self.process.wait()


def run(root):
    listener = '127.0.0.1:' + str(port())
    peer = Node(root, 'meglabitd.exe', ['-bind='+listener])
    gui = Node(root, 'meglabit-qt.exe', ['-listen=0', '-splash=0', '-choosedatadir=0'])
    try:
        peer.start()
        gui.start()
        gui.rpc('addnode', listener, 'onetry')
        gui.wait(lambda: gui.rpc('getconnectioncount') > 0)
        address = gui.rpc('getnewaddress')
        assert address.startswith('meglabitreg:')
        for prefix in ('meglabit', 'bitcoincash', 'bchreg'):
            assert not gui.rpc('validateaddress', prefix+':'+address.split(':')[1])['isvalid']
        payout = peer.rpc('getnewaddress')
        backup = root/'backup.dat'
        gui.rpc('backupwallet', windows_path(backup))
        gui.rpc('generatetoaddress', 1, address)
        assert gui.rpc('getwalletinfo')['immature_balance'] == 25
        gui.rpc('generatetoaddress', 100, payout)
        peer.wait(lambda: peer.rpc('getblockcount') == 101)
        assert gui.rpc('getbalance') == 25
        gui.close()
        wallet = gui.dir/'regtest/wallets/wallet.dat'
        wallet.rename(wallet.with_suffix('.original'))
        shutil.copy2(backup, wallet)
        gui.start()
        assert gui.rpc('getbalance') == 25
        gui.rpc('addnode', listener, 'onetry')
        gui.wait(lambda: gui.rpc('getconnectioncount') > 0)
        txid = gui.rpc('sendtoaddress', payout, '1.00000001')
        peer.wait(lambda: txid in peer.rpc('getrawmempool'))
        peer.rpc('generatetoaddress', 1, payout)
        gui.wait(lambda: gui.rpc('getblockcount') == 102)
        assert peer.rpc('gettransaction', txid)['amount'] == Decimal('1.00000001')
        gui.close()
        gui.start()
        tx = gui.rpc('gettransaction', txid)
        assert tx['confirmations'] == 1 and tx['fee'] < 0
        assert gui.rpc('getbalance') == Decimal('23.99999999') + tx['fee']
        assert gui.rpc('getbestblockhash') == peer.rpc('getbestblockhash')
        print(json.dumps(dict(runtime='Wine' if wine else 'Windows', restored=True,
                              height=102, txid=txid, received='1.00000001',
                              fee=str(tx['fee']), restarted=True)))
    except Exception:
        for node in (gui, peer):
            for path in [node.dir/'process.log', node.dir/'regtest/debug.log']:
                if path.exists():
                    print(path.read_text(errors='replace')[-1100:], file=sys.stderr)
        raise
    finally:
        try:
            gui.close()
        finally:
            peer.close()


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Assertions must be enabled')
    with tempfile.TemporaryDirectory(prefix='MeglaBit test ') as tmp:
        run(Path(tmp))
