#!/usr/bin/env python3
"""Private software-only gateway exercise. Requires loopback network isolation."""
from decimal import Decimal
import json
import os
from pathlib import Path
import socket
import time

from test_framework.meglabit_gateway import connection, DIFFICULTIES, reconcile, sample
from test_framework.script import CScript
from test_framework.test_framework import BitcoinTestFramework, SkipTest
from test_framework.util import assert_equal, connect_nodes, wait_until


class GatewayTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 4
        self.setup_clean_chain = True
        self.bind_to_localhost_only = False
        self.extra_args = [['-bind=127.0.0.1', '-rpcbind=127.0.0.1', '-rpcallowip=127.0.0.1',
                            '-connect=0'] for _ in range(self.num_nodes)]
        for args in self.extra_args[:2]:
            args.append('-disablewallet')

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()
        if not __debug__ or os.geteuid() == 0 or socket.if_nameindex() != [(1, 'lo')]:
            raise SkipTest('Use the isolated regtest network wrapper')

    def run_test(self):
        server, verifier, owner, recipient = self.nodes
        address = owner.getnewaddress()
        script = CScript(bytes.fromhex(owner.getaddressinfo(address)['scriptPubKey']))
        ledger = Path(self.options.tmpdir)/'disposable.sqlite'
        easy, harder = DIFFICULTIES
        subsidy = 2500000000
        with connection(server, script, ledger) as (client, session, db):
            initial = client.job(easy)
            assert not initial[4]
            share, digest = sample(initial, session, easy, 'share')
            client.call('submit', share)
            assert_equal(db.execute('SELECT * FROM shares').fetchall(), [(digest, 0)])
            client.call('submit', share, expect=22)
            client.call('submit', share[:4]+['00'], expect=20)
            client.call('submit', ['other']+share[1:], expect=24)
            assert_equal(reconcile(db, server), [])
            second = client.job(harder)
            client.call('submit', share, expect=21)
            low, _ = sample(second, session, harder, 'low')
            client.call('submit', low, expect=23)
            good, digest2 = sample(second, session, harder, 'share')
            client.call('submit', good)
            client.call('submit', good, expect=22)
            assert_equal(db.execute('SELECT count(*) FROM shares').fetchone()[0], 2)
            assert_equal(reconcile(db, server), [])
            self.log.info('Two difficulty levels, accepted shares and rejection cases verified')
            first_block, first = sample(second, session, harder, 'block')
            client.call('submit', first_block, lose_reply=True)
            assert_equal(db.execute('SELECT state FROM credits').fetchall(), [('pending',)])
        self.sync_blocks(wait=0.05)
        for node in self.nodes:
            assert_equal(node.getblockhash(1), first)
            coinbase = node.getblock(first, 2)['tx'][0]
            assert_equal(coinbase['vout'][0]['value'], Decimal('25'))
            assert_equal(coinbase['vout'][0]['scriptPubKey']['hex'], script.hex())
        self.restart_node(0)
        connect_nodes(server, verifier)
        wait_until(lambda: server.getconnectioncount() == 1)
        self.sync_blocks(wait=0.05)
        with connection(server, script, ledger) as (client, session2, db):
            assert session != session2
            assert_equal(reconcile(db, server), [(1, subsidy, 'immature')])
            assert_equal(reconcile(db, verifier), [(1, subsidy, 'immature')])
            assert_equal(db.execute('SELECT coinbase FROM credits').fetchone()[0], coinbase['txid'])
            client.call('submit', first_block, expect=21)
            assert_equal(db.execute('SELECT count(*) FROM credits').fetchone()[0], 1)
            assert_equal(owner.getwalletinfo()['immature_balance'], Decimal('25'))
            self.log.info('Accepted height one survived lost reply, gateway reconnect and node restart')
            old = client.job(easy)
            stale, _ = sample(old, session2, easy, 'share')
            receiver_address = recipient.getnewaddress()
            recipient.generatetoaddress(99, receiver_address)
            self.sync_blocks(wait=0.05)
            client.call('submit', stale, expect=21)
            assert_equal(owner.getbalance(), 0)
            assert_equal(reconcile(db, server), [(1, subsidy, 'immature')])
            recipient.generatetoaddress(1, receiver_address)
            self.sync_blocks(wait=0.05)
            assert_equal(owner.getbalance(), 25)
            assert_equal(reconcile(db, server), [(1, subsidy, 'mature')])
            amount = Decimal('1.00000001')
            txid = owner.sendtoaddress(recipient.getnewaddress(), amount)
            self.sync_all()
            fee = -owner.gettransaction(txid)['fee']
            assert 0 < fee < Decimal('0.01')
            wait_until(lambda: any(tx['txid'] == txid for tx in server.getblocktemplate()['transactions']),
                       timeout=20)
            start = time.monotonic()
            paid = client.job(easy)
            assert_equal(len(paid[4]), 1)
            payment, second_hash = sample(paid, session2, easy, 'block')
            client.call('submit', payment)
            client.call('submit', payment, expect=22)
            self.sync_blocks(wait=0.05)
            seconds = round(time.monotonic()-start, 4)
            value = subsidy + int(fee*100000000)
            for node in (server, verifier):
                assert_equal(node.getblockhash(102), second_hash)
                block = node.getblock(second_hash, 2)
                assert_equal(block['tx'][1]['txid'], txid)
                assert_equal(block['tx'][0]['vout'][0]['value'], Decimal('25') + fee)
                assert_equal(block['tx'][0]['vout'][0]['scriptPubKey']['hex'], script.hex())
                assert_equal(reconcile(db, node), [(1, subsidy, 'mature'), (102, value, 'immature')])
            assert_equal(recipient.gettransaction(txid)['amount'], amount)
            assert_equal(owner.getbalance(), Decimal('25') - amount - fee)
            assert_equal(owner.getwalletinfo()['immature_balance'], Decimal('25') + fee)
            # Remove the second candidate only on the four disposable nodes.
            for node in self.nodes:
                node.invalidateblock(second_hash)
            self.sync_blocks(wait=0.05)
            assert_equal(reconcile(db, server), [(1, subsidy, 'mature'), (102, value, 'orphan')])
            assert_equal(owner.getwalletinfo()['immature_balance'], 0)
            assert_equal(recipient.gettransaction(txid)['confirmations'], 0)
            wait_until(lambda: txid in recipient.getrawmempool())
            replacement = recipient.generatetoaddress(1, receiver_address)[0]
            self.sync_blocks(wait=0.05)
            assert replacement != second_hash
            assert_equal(recipient.gettransaction(txid)['confirmations'], 1)
            assert_equal(owner.getbalance(), Decimal('25') - amount - fee)
            assert_equal(owner.getwalletinfo()['immature_balance'], 0)
            assert_equal(reconcile(db, verifier), [(1, subsidy, 'mature'), (102, value, 'orphan')])
        with connection(server, script, ledger) as (client, session3, db):
            assert session3 not in (session, session2)
            client.call('submit', payment, expect=21)
            assert_equal(db.execute('SELECT count(*),sum(candidate) FROM shares').fetchone(), (4, 2))
            assert_equal(reconcile(db, server), [(1, subsidy, 'mature'), (102, value, 'orphan')])
            assert_equal(reconcile(db, verifier), reconcile(db, server))
            assert_equal(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            assert client.job(harder)[0] != paid[0]
        remainder = owner.getbalance()
        # Two independent spends produce an odd number of leaves including the coinbase.
        forward = owner.sendtoaddress(recipient.getnewaddress(), Decimal('0.5'))
        backward = recipient.sendtoaddress(owner.getnewaddress(), Decimal('0.25'))
        self.sync_all()
        fees = -owner.gettransaction(forward)['fee'] - recipient.gettransaction(backward)['fee']
        wait_until(lambda: {tx['txid'] for tx in server.getblocktemplate()['transactions']}
                   == {forward, backward}, timeout=20)
        with connection(server, script, ledger) as (client, session4, db):
            jobs = client.job(harder)
            assert_equal(len(jobs[4]), 2)
            request, final = sample(jobs, session4, harder, 'block')
            client.call('submit', request)
            self.sync_blocks(wait=0.05)
            for node in self.nodes:
                assert_equal(node.getblockhash(103), final)
                block = node.getblock(final, 2)
                assert_equal({tx['txid'] for tx in block['tx'][1:]}, {forward, backward})
                assert_equal(block['tx'][0]['vout'][0]['value'], Decimal('25')+fees)
            assert_equal(reconcile(db, server), [(1, subsidy, 'mature'), (102, value, 'orphan'),
                         (103, subsidy+int(fees*100000000), 'immature')])
            assert_equal(reconcile(db, verifier), reconcile(db, server))
            assert_equal(owner.getwalletinfo()['immature_balance'], Decimal('25')+fees)
            assert_equal(db.execute('SELECT count(*),sum(candidate) FROM shares').fetchone(), (5, 3))
        self.log.info('GATEWAY %s', json.dumps(dict(hardware=False, provider=False, nodes=4,
                      accepted_nonblock=2, candidates=3, mature=1, orphaned=1, immature=1,
                      payment=str(amount), fee=str(fee), remainder_at_102=str(remainder), duplicate=True,
                      stale=True, restart=True, lost_reply=True, replacement=True, seconds=seconds,
                      two_transfers=True, combined_fees=str(fees))))


if __name__ == '__main__':
    GatewayTest().main()
