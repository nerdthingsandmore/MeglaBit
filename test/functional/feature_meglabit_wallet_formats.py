#!/usr/bin/env python3
"""Check the address returned by wallet and validation RPCs on private regtest."""
import re

from test_framework import cashaddr
from test_framework.address import byte_to_base58
from test_framework.meglabit_profile import load_draft
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal, assert_raises_rpc_error


class WalletFormats(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.setup_clean_chain = True
        self.supports_cli = True
        self.bind_to_localhost_only = False
        self.local = ["-listen=0", "-connect=0", "-dnsseed=0", "-discover=0", "-keypool=4",
                      "-rpcbind=127.0.0.1", "-rpcallowip=127.0.0.1"]
        self.extra_args = [self.local.copy()]

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()

    def run_test(self):
        node = self.nodes[0]
        assert_equal(node.getblockchaininfo()["chain"], "regtest")
        draft = load_draft()["encoding"]
        prefix = "meglabitreg"
        receive, change = node.getnewaddress(), node.getrawchangeaddress()
        assert receive.startswith(prefix + ":") and change.startswith(prefix + ":")
        for legacy in (False, True):
            if legacy:
                self.restart_node(0, extra_args=self.local + ["-usecashaddr=0"])
            for branch, address in enumerate((receive, change)):
                info = node.getaddressinfo(address)
                assert info["ismine"] and info["hdseedid"] == node.getwalletinfo()["hdseedid"]
                assert re.fullmatch(rf"m/0'/{branch}'/[0-9]+'", info["hdkeypath"])
                assert_equal(info["ischange"], bool(branch))
                assert_equal(info["address"].startswith(prefix + ":"), not legacy)
                # A token-aware spelling must refer to the same owned destination.
                token = cashaddr.encode_full(prefix, cashaddr.TOKEN_PUBKEY_TYPE, cashaddr.decode(address)[2])
                owned = node.getaddressinfo(token)
                assert_equal(owned["scriptPubKey"], info["scriptPubKey"])
                assert_equal(owned["hdkeypath"], info["hdkeypath"])
                assert_equal(owned["address"], token)
                assert owned["istokenaware"] and owned["ismine"]

            for kind, size in ((0, 20), (1, 20), (1, 32), (2, 20), (3, 20), (3, 32)):
                payload = bytes(range(size))
                full = cashaddr.encode_full(prefix, kind, payload)
                token = kind >= 2
                script = bool(kind & 1)
                encoded = byte_to_base58(payload, 125 if script else 65)
                canonical = encoded if legacy and not token else full
                for address in (full, full.upper(), full.split(":")[1]):
                    valid = node.validateaddress(address)
                    wallet = node.getaddressinfo(address)
                    for result in (valid, wallet):
                        assert_equal(result["address"], canonical)
                        assert_equal(result["istokenaware"], token)
                        assert_equal(result["isscript"], script)
                    assert_equal(valid["scriptPubKey"], wallet["scriptPubKey"])
                # Legacy cannot signal token intent. It must never infer that bit.
                assert not node.getaddressinfo(encoded)["istokenaware"]
                assert_equal(node.validateaddress(encoded)["scriptPubKey"], wallet["scriptPubKey"])
                foreign = cashaddr.encode_full(draft["cashaddr_prefix"], kind, payload)
                foreign_legacy = byte_to_base58(payload, draft["legacy_versions"]["p2sh" if script else "p2pkh"])
                for invalid in (foreign, foreign.split(":")[1], foreign_legacy,
                                cashaddr.encode_full("meglabit", kind, payload), "M" + full[1:],
                                prefix + ":" + full, full[:-1] + ("q" if full[-1] != "q" else "p")):
                    assert_equal(node.validateaddress(invalid)["isvalid"], False)
                    assert_raises_rpc_error(-5, "Invalid address", node.getaddressinfo, invalid)
            self.log.info("PASS six destination types, receive and change paths, legacy output %s", legacy)


if __name__ == "__main__":
    WalletFormats().main()
