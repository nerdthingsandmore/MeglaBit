#!/usr/bin/env python3
"""MEGB local chain: reward, relay, send, overclaim rejection and restart."""
import json
import base64
import http.client
import socket
import stat
import struct
import subprocess
from decimal import Decimal
from pathlib import Path

from test_framework import cashaddr
from test_framework.address import byte_to_base58
from test_framework.blocktools import create_block, create_coinbase
from test_framework.meglabit_profile import load_draft
from test_framework.messages import COIN, ToHex, hash256, msg_version
from test_framework.script import CScript, OP_0
from test_framework.test_framework import BitcoinTestFramework
from test_framework.txtools import pad_tx
from test_framework.util import assert_equal, assert_raises_rpc_error, connect_nodes_bi, p2p_port, rpc_port


class MeglaBitRegtest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 2
        self.setup_clean_chain = True
        self.supports_cli = True
        # Explicit bindings below; avoid duplicating the framework config bind.
        self.bind_to_localhost_only = False
        local = ["-bind=127.0.0.1", "-rpcbind=127.0.0.1", "-rpcallowip=127.0.0.1", "-connect=0"]
        self.extra_args = [local.copy(), local.copy()]

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()

    def run_test(self):
        draft = load_draft()
        miner, receiver = self.nodes
        genesis = "7a6e4d7e0a7c97071c2ca945dc5a9be1e8f476171eabdd819b2af84ba1636c39"
        for node in self.nodes:
            assert_equal(node.getblockchaininfo()["chain"], "regtest")
            assert_equal(node.getblockhash(0), genesis)
            cookie = Path(node.datadir, "regtest", ".cookie")
            assert_equal(stat.S_IMODE(cookie.stat().st_mode), 0o600)
        # The actual HTTP service must deny requests without valid authentication.
        denied_statuses = []
        for auth in (None, "Basic " + base64.b64encode(b"invalid:invalid").decode()):
            connection = http.client.HTTPConnection("127.0.0.1", rpc_port(0), timeout=10)
            headers = {"Content-Type": "application/json"}
            if auth is not None:
                headers["Authorization"] = auth
            connection.request("POST", "/", json.dumps(dict(method="getblockchaininfo", params=[], id=1)), headers)
            response = connection.getresponse()
            denied_statuses.append(response.status)
            response.read()
            connection.close()
        assert_equal(denied_statuses, [401, 401])
        address = miner.getnewaddress()
        receive = receiver.getnewaddress()
        assert address.startswith("meglabitreg:")
        assert receive.startswith("meglabitreg:")
        message = "MeglaBit regtest ownership check"
        signature = miner.signmessage(address, message)
        assert receiver.verifymessage(address, signature, message)
        assert not receiver.verifymessage(address, signature, message + "!")
        assert_equal(receiver.validateaddress(receive)["isvalid"], True)
        assert_equal(receiver.validateaddress(receive[:-1] + ("q" if receive[-1] != "q" else "p"))["isvalid"], False)
        assert_equal(receiver.validateaddress("bchreg:" + receive.split(":")[1])["isvalid"], False)

        template = miner.getblocktemplate()
        assert_equal(template["height"], 1)
        assert_equal(template["previousblockhash"], genesis)
        assert_equal(template["bits"], "207fffff")
        assert_equal(template["coinbasevalue"], 25 * COIN)
        # Valid work under a harder claimed target is still the wrong target.
        cb = create_coinbase(1, nValue=25 * COIN)
        cb.vin[0].scriptSig = CScript([1, OP_0])
        pad_tx(cb)
        cb.rehash()
        for bits, timestamp, reason in [
                (0x203fffff, template["curtime"], "bad-diffbits"),
                (0x207fffff, template["mintime"] - 1, "time-too-old"),
                (0x207fffff, template["curtime"] + 10800, "time-too-new")]:
            bad = create_block(genesis, cb, timestamp)
            bad.nVersion = 4
            bad.nBits = bits
            bad.solve()
            assert_equal(miner.submitblock(ToHex(bad)), reason)
            assert_equal(miner.getblockcount(), 0)
        first = miner.generatetoaddress(1, address)[0]
        self.sync_all()
        assert_equal(miner.getbalance(), 0)
        assert_equal(miner.getwalletinfo()["immature_balance"], 25)
        assert_raises_rpc_error(-6, "Insufficient funds", miner.sendtoaddress, receive, 1)
        coinbase = miner.getblock(first, 2)["tx"][0]
        reward_index = next(index for index, output in enumerate(coinbase["vout"]) if output["value"] > 0)
        immature = miner.createrawtransaction([{"txid": coinbase["txid"], "vout": reward_index}],
                                              {receive: "24.99"})
        signed = miner.signrawtransactionwithwallet(immature)
        assert signed["complete"]
        assert_raises_rpc_error(-26, "bad-txns-premature-spend-of-coinbase",
                                miner.sendrawtransaction, signed["hex"])

        # The real block validator must reject one atomic unit of excess reward.
        parent = miner.getblock(first)
        overpaid = create_coinbase(2, nValue=25 * COIN + 1)
        overpaid.vin[0].scriptSig = CScript([2, OP_0])
        pad_tx(overpaid)
        overpaid.rehash()
        invalid = create_block(first, overpaid, parent["time"] + 1)
        invalid.nVersion = 4
        invalid.solve()
        assert_equal(miner.submitblock(ToHex(invalid)), "bad-cb-amount")
        assert_equal(miner.getblockcount(), 1)

        miner.generatetoaddress(100, address)
        self.sync_all()
        # Re-encode the actual recipient with fresh checksums so only the network differs.
        prefix, kind, payload = cashaddr.decode(receive)
        assert_equal((prefix, kind), ("meglabitreg", cashaddr.PUBKEY_TYPE))
        encoding = draft["encoding"]
        foreign = cashaddr.encode_full(encoding["cashaddr_prefix"], kind, payload)
        assert_equal(cashaddr.decode(foreign), (encoding["cashaddr_prefix"], kind, payload))
        balance_before = miner.getbalance()
        assert balance_before >= 1
        for invalid_address in (foreign, foreign.upper(), foreign.split(":")[1],
                                byte_to_base58(payload, encoding["legacy_versions"]["p2pkh"])):
            assert_equal(miner.validateaddress(invalid_address)["isvalid"], False)
            assert_raises_rpc_error(-5, "Invalid address", miner.sendtoaddress, invalid_address, 1)
        assert_equal(miner.getbalance(), balance_before)
        assert_equal(miner.getrawmempool(), [])
        assert_equal(receiver.getrawmempool(), [])
        txid = miner.sendtoaddress(receive, Decimal("1"))
        self.sync_mempools()
        assert miner.getblocktemplate()["coinbasevalue"] > 25 * COIN
        miner.generatetoaddress(1, address)
        self.sync_all()
        tx = receiver.gettransaction(txid)
        assert_equal(tx["amount"], Decimal("1"))
        assert tx["confirmations"] >= 1
        tip = miner.getbestblockhash()
        height = miner.getblockcount()
        first_block = miner.getblock(first, 2)
        assert_equal(sum(out["value"] for out in first_block["tx"][0]["vout"]), Decimal("25"))
        balance = receiver.getbalance()
        self.restart_node(0)
        self.restart_node(1)
        connect_nodes_bi(self.nodes[0], self.nodes[1])
        self.sync_all()
        for node in self.nodes:
            assert_equal(node.getblockhash(0), genesis)
            assert_equal(node.getbestblockhash(), tip)
            assert_equal(node.getblockcount(), height)
            assert not Path(node.datadir, draft["data_directory"]).exists()
            with Path(node.datadir, "regtest/blocks/blk00000.dat").open("rb") as blocks:
                magic = blocks.read(4).hex()
                assert_equal(magic, "4d454752")
                assert magic != draft["disk_magic_hex"]
        assert_equal(receiver.getbalance(), balance)
        assert receiver.gettransaction(txid)["confirmations"] >= 1
        # Unsupported public modes must fail on a fresh datadir before startup.
        unsupported = Path(self.options.tmpdir, "unsupported-profile")
        unsupported.mkdir()
        for program in (self.options.bitcoind, self.options.bitcoincli):
            for flag, reason in (("-testnet", "supports only -regtest"),
                                 ("-" + draft["network"], "Invalid parameter"),
                                 ("-chain=" + draft["network"], "Invalid parameter")):
                result = subprocess.run([program, f"-datadir={unsupported}", flag],
                                        capture_output=True, text=True, timeout=15)
                assert result.returncode != 0 and reason in result.stderr
                assert not any(unsupported.iterdir())
            config = unsupported / "meglabit.conf"
            config.write_text("testnet=1\n", encoding="ascii")
            result = subprocess.run([program, f"-datadir={unsupported}"],
                                    capture_output=True, text=True, timeout=15)
            assert result.returncode != 0 and "supports only -regtest" in result.stderr
            assert list(unsupported.iterdir()) == [config]
            config.unlink()
        for flags in ([], ["-chipnet"], ["-testnet4"], ["-scalenet"]):
            result = subprocess.run([self.options.bitcoind, f"-datadir={unsupported}", *flags],
                                    capture_output=True, text=True, timeout=15)
            assert result.returncode != 0
            assert ("proof" in result.stderr.lower()) if not flags else ("supports only -regtest" in result.stderr)
        for option in ("-axionactivationtime", "-upgrade2027activationtime"):
            result = subprocess.run([self.options.bitcoind, f"-datadir={unsupported}",
                                     "-regtest", f"{option}=0"],
                                    capture_output=True, text=True, timeout=15)
            assert result.returncode != 0
            assert "activation overrides are disabled" in result.stderr
        # Standard version message, changing only the four network bytes.
        version = msg_version().serialize()
        body = b"version" + bytes(5) + struct.pack("<I", len(version)) + hash256(version)[:4] + version
        for magic in ("dab5bffa", draft["connections"]["p2p_magic_hex"]):
            with miner.assert_debug_log(["INVALID MESSAGESTART"]):
                with socket.create_connection(("127.0.0.1", p2p_port(0)), timeout=10) as peer:
                    peer.sendall(bytes.fromhex(magic) + body)
                    try:
                        assert_equal(peer.recv(1), b"")
                    except ConnectionResetError:
                        pass
        with socket.create_connection(("127.0.0.1", p2p_port(0)), timeout=10) as peer:
            peer.sendall(bytes.fromhex("6d656772") + body)
            with peer.makefile("rb") as reply:
                assert_equal(reply.read(11), bytes.fromhex("6d656772") + b"version")
        # Fresh default startup must not expose a P2P listener on this dev build.
        self.restart_node(1, extra_args=["-rpcbind=127.0.0.1", "-rpcallowip=127.0.0.1"])
        with socket.socket() as probe:
            assert probe.connect_ex(("127.0.0.1", p2p_port(1))) != 0
        assert_equal(receiver.getbalance(), balance)
        evidence = dict(genesis_hash=genesis, block1_hash=first, tip_hash=tip,
                        height=height, txid=txid, receive_address=receive,
                        received_megb=str(tx["amount"]), confirmations=tx["confirmations"],
                        version=miner.getnetworkinfo()["subversion"], restart_passed=True,
                        wrong_network_rejected=True, unsupported_profiles_rejected=True,
                        draft_payments_rejected=4, draft_wire_rejected=True,
                        draft_selector_rejected=True, regtest_disk_magic_checked=True,
                        rpc_auth_denied_statuses=denied_statuses, cookie_permissions="0600",
                        default_p2p_listener_disabled=True,
                        activation_overrides_rejected=True, signed_message_checked=True,
                        incorrect_target_and_times_rejected=True,
                        first_template=template)
        Path(self.options.tmpdir, "meglabit-result.json").write_text(json.dumps(evidence, indent=2))
        self.log.info("MEGB result: %s", json.dumps(evidence, sort_keys=True))


if __name__ == "__main__":
    MeglaBitRegtest().main()
