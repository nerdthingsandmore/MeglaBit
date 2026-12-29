#!/usr/bin/env python3
"""Build a height-one job from RPC and exercise stale work on local nodes."""
import json
from decimal import Decimal

from test_framework.blocktools import create_block, create_coinbase
from test_framework.messages import ToHex
from test_framework.script import CScript, OP_0
from test_framework.test_framework import BitcoinTestFramework
from test_framework.txtools import pad_tx
from test_framework.util import assert_equal


class Template(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 4
        self.setup_clean_chain = True
        self.bind_to_localhost_only = False
        self.extra_args = [["-bind=127.0.0.1", "-rpcbind=127.0.0.1",
                            "-rpcallowip=127.0.0.1", "-connect=0"] for _ in range(self.num_nodes)]
        for args in self.extra_args[:2]:
            args.append('-disablewallet')

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()

    def run_test(self):
        server, verifier, owner, receiver = self.nodes
        for node in self.nodes:
            assert_equal(node.getblockcount(), 0)
            assert_equal(node.getblockchaininfo()['chain'], 'regtest')
        address = owner.getnewaddress()
        payout = CScript(bytes.fromhex(owner.getaddressinfo(address)['scriptPubKey']))
        job = server.getblocktemplate()
        second = verifier.getblocktemplate()
        for key in ('previousblockhash', 'height', 'version', 'bits', 'target', 'mintime',
                    'coinbasevalue', 'transactions', 'sizelimit', 'sigoplimit'):
            assert_equal(job[key], second[key])
        assert_equal(job['previousblockhash'], '7a6e4d7e0a7c97071c2ca945dc5a9be1e8f476171eabdd819b2af84ba1636c39')
        assert_equal(job['bits'], '207fffff')
        assert_equal(int(job['target'], 16), 0x7fffff << 232)
        self.log.info('Two fresh regtest jobs agree at height one before mining')
        assert_equal(job['previousblockhash'], owner.getbestblockhash())
        assert_equal(job['height'], 1)
        assert_equal(job['coinbasevalue'], 2500000000)
        assert_equal(job['transactions'], [])

        def solve(tag):
            reward = create_coinbase(1, scriptPubKey=payout, nValue=job['coinbasevalue'])
            reward.vin[0].scriptSig = CScript([1, OP_0, tag])
            pad_tx(reward)
            reward.rehash()
            block = create_block(job['previousblockhash'], reward, job['curtime'])
            block.nVersion = job['version']
            block.nBits = int(job['bits'], 16)
            block.solve()
            assert int(block.hash, 16) <= int(job['target'], 16)
            return block

        candidate, other = solve(b'local-a'), solve(b'local-b')
        for block in (candidate, other):
            for node in (server, verifier):
                assert_equal(node.getblocktemplate({'mode': 'proposal', 'data': ToHex(block)}), None)
                assert_equal(node.getblockcount(), 0)
        assert_equal(server.submitblock(ToHex(candidate)), None)
        self.sync_blocks()
        assert_equal(owner.getbestblockhash(), candidate.hash)
        assert_equal(server.submitblock(ToHex(candidate)), 'duplicate')
        stale = server.getblocktemplate({'mode': 'proposal', 'data': ToHex(other)})
        assert_equal(stale, 'inconclusive-not-best-prevblk')
        assert_equal(server.getblocktemplate()['previousblockhash'], candidate.hash)
        assert_equal(owner.getwalletinfo()['immature_balance'], Decimal('25'))
        owner.generatetoaddress(100, receiver.getnewaddress())
        self.sync_blocks()
        matured = owner.getbalance()
        assert_equal(matured, Decimal('25'))
        amount = Decimal('1.00000001')
        txid = owner.sendtoaddress(receiver.getnewaddress(), amount)
        self.sync_all()
        fee = -owner.gettransaction(txid)['fee']
        assert fee > 0
        receiver.generatetoaddress(1, receiver.getnewaddress())
        self.sync_all()
        assert_equal(owner.getbalance(), Decimal('25') - amount - fee)
        assert_equal(receiver.gettransaction(txid)['amount'], amount)
        assert_equal(receiver.gettransaction(txid)['confirmations'], 1)
        assert_equal(owner.gettransaction(txid)['confirmations'], 1)
        self.log.info('Confirmed test spend %s, fee %s, remaining %s', amount, fee, owner.getbalance())
        self.log.info('TEMPLATE %s', json.dumps(dict(block=candidate.hash, duplicate=True,
                      stale=stale, mature_megb=str(matured), spent=str(amount), hardware=False)))


if __name__ == '__main__':
    Template().main()
