#!/usr/bin/env python3
"""Synthetic post-maturity split payment, lost acknowledgment and replacement block."""
from contextlib import closing
from dataclasses import replace
from decimal import Decimal
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys

from test_framework.meglabit_gateway import connection, DIFFICULTIES, reconcile, sample
from test_framework.meglabit_settlement import Hold, Receipt, Terms, UNIT, check_reward_outputs, units
from test_framework.script import CScript
from test_framework.test_framework import BitcoinTestFramework, SkipTest
from test_framework.util import assert_equal, connect_nodes, wait_until


def withheld(expected, call, *args):
    try:
        call(*args)
    except Hold as exc:
        assert_equal(str(exc), expected)
    else:
        raise AssertionError('Expected a hold for '+expected)


def coins(n):
    return Decimal(n)/UNIT


class Settlement(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 5
        self.setup_clean_chain = True
        self.bind_to_localhost_only = False
        self.extra_args = [['-bind=127.0.0.1', '-rpcbind=127.0.0.1', '-rpcallowip=127.0.0.1',
                            '-connect=0', '-txindex=1'] for _ in range(self.num_nodes)]
        for i in (0, 1):
            self.extra_args[i].append('-disablewallet')

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()
        if (not __debug__ or os.geteuid() == 0 or socket.if_nameindex() != [(1, 'lo')]
                or self.options.trace_rpc or self.options.nocleanup or self.options.noshutdown):
            raise SkipTest('Unprivileged loopback trial only, no RPC tracing or retained wallets')

    def run_test(self):
        server, verifier, treasury, left, right = self.nodes
        watchers = (server, verifier)
        path = Path(self.options.tmpdir)/'round.sqlite'
        addresses = (left.getnewaddress(), right.getnewaddress(), treasury.getnewaddress())
        reward = treasury.getnewaddress()
        script = CScript(bytes.fromhex(treasury.getaddressinfo(reward)['scriptPubKey']))
        terms = Terms()
        miner = left.getnewaddress()
        left.generatetoaddress(101, miner)
        self.sync_blocks(wait=0.05)
        fuel = left.listunspent(101)[0]
        fee = 1001
        transfer = left.createrawtransaction([dict(txid=fuel['txid'], vout=fuel['vout'])],
                                             {left.getnewaddress(): coins(25*UNIT-fee)})
        payment = left.sendrawtransaction(left.signrawtransactionwithwallet(transfer)['hex'])
        self.sync_mempools(wait=0.05)

        def candidate():
            wait_until(lambda: payment in [tx['txid'] for tx in server.getblocktemplate()['transactions']],
                       timeout=20)
            with connection(server, script, path) as (worker, session, db):
                job = worker.job(DIFFICULTIES[0])
                assert_equal(len(job[4]), 1)
                share, share_id = sample(job, session, DIFFICULTIES[0], 'share')
                worker.call('submit', share)
                worker.call('submit', share, expect=22)
                assert_equal(db.execute('SELECT candidate FROM shares WHERE hash=?', (share_id,)).fetchone(), (0,))
                work, digest = sample(job, session, DIFFICULTIES[0], 'block')
                worker.call('submit', work)
                worker.call('submit', work, expect=22)
            self.sync_blocks(wait=0.05)
            assert_equal(server.getblockhash(102), digest)
            return digest

        def receipt(db, block, destination=addresses, rule=terms, source=script.hex()):
            return Receipt(db, block, watchers, source, destination, rule)

        orphan = candidate()
        for node in self.nodes:
            node.invalidateblock(orphan)
        self.sync_blocks(wait=0.05)
        wait_until(lambda: payment in server.getrawmempool())
        digest = candidate()
        assert digest != orphan
        gross = 25*UNIT+fee
        with closing(sqlite3.connect(path)) as db:
            assert_equal(db.execute('SELECT count(*),sum(candidate) FROM shares').fetchone(), (4, 2))
            assert_equal(sorted(row[2] for row in reconcile(db, server)), ['immature', 'orphan'])
            withheld('reward off chain', receipt(db, orphan).evidence)
            withheld('immature reward', receipt(db, digest).evidence)
            assert_equal(db.execute('SELECT COUNT(*) FROM payments').fetchone()[0], 0)
        self.log.info('PASS ordinary and duplicate shares excluded from rewards, orphan and immature payments withheld')
        left.generatetoaddress(99, miner)
        self.sync_blocks(wait=0.05)
        with closing(sqlite3.connect(path)) as db:
            assert_equal(server.getblockheader(digest)['confirmations'], 100)
            withheld('immature reward', receipt(db, digest).evidence)
        left.generatetoaddress(1, miner)
        self.sync_blocks(wait=0.05)
        assert_equal(server.getblockheader(digest)['confirmations'], 101)
        assert_equal(units(treasury.getbalance()), gross)
        amounts = terms.allocation(gross)
        assert_equal(amounts, (1234374895, 1234374894, 31250012))
        stages = []
        with closing(sqlite3.connect(path)) as db:
            assert_equal(sorted(row[2] for row in reconcile(db, verifier)), ['mature', 'orphan'])
            check = receipt(db, digest)
            tip, coinbase, _, _, subsidy, found_fee = check.evidence()
            assert_equal((tip, subsidy, found_fee), (verifier.getbestblockhash(), 25*UNIT, fee))
            withheld('reward off chain', receipt(db, orphan).evidence)
            withheld('missing block credit', receipt(db, '0'*64).evidence)
            withheld('wrong reward destination', receipt(db, digest, source='6a').evidence)
            first = server.getblock(digest, 2)['tx'][0]['vout'][0]
            for extra in (dict(first, value=0), dict(first, value=coins(1), scriptPubKey={'hex': '6a'})):
                withheld('unexpected secondary reward', check_reward_outputs, [first, extra], script.hex())
            withheld('unexpected token output', check_reward_outputs, [dict(first, tokenData={})], script.hex())
            db.execute('UPDATE credits SET value=value+1 WHERE block=?', (digest,))
            withheld('reward amount mismatch', check.evidence)
            db.rollback()
            withheld('wrong network', receipt(db, digest, ('bitcoincash:invalid', *addresses[1:])).evidence)
            duplicate = (addresses[0], addresses[0], addresses[2])
            withheld('duplicate recipient script', receipt(db, digest, duplicate).evidence)
            withheld('below threshold', receipt(db, digest, rule=replace(terms, minimum=amounts[0])).evidence)
            assert_equal(replace(terms, minimum=amounts[1]).allocation(gross), amounts)
            inputs = [dict(txid=coinbase, vout=0)]
            recipients = {k: coins(v) for k, v in zip(addresses, amounts)}
            unsigned = treasury.createrawtransaction(inputs, recipients)
            withheld('payment not accepted', check.record, unsigned)
            wrong = treasury.createrawtransaction([dict(txid=coinbase, vout=1)], recipients)
            withheld('wrong funding output', check.record, wrong)
            shifted = (amounts[0]-1, amounts[1]+1, amounts[2])
            altered = treasury.createrawtransaction(inputs, {k: coins(v) for k, v in zip(addresses, shifted)})
            withheld('output mismatch', check.record, altered)
            signed = treasury.signrawtransactionwithwallet(unsigned)
            assert signed['complete']
            raw = signed['hex']
            txid = check.record(raw)
            assert_equal(check.record(raw), txid)
            alternate = treasury.signrawtransactionwithwallet(treasury.createrawtransaction(inputs, recipients, 1))
            assert alternate['complete'] and alternate['hex'] != raw
            assert server.testmempoolaccept([alternate['hex']])[0]['allowed']
            withheld('changed payment intent', check.record, alternate['hex'])
            assert_equal(check.inspect()['status'], 'prepared')
            withheld('changed contract', receipt(db, digest, addresses[::-1]).inspect)
            db.execute("UPDATE payments SET txid=?", ('0'*64,))
            withheld('changed transaction', check.inspect)
            db.rollback()
            assert_equal(db.execute('SELECT COUNT(*) FROM payments').fetchone()[0], 1)
        self.log.info('PASS subsidy and fees, thresholds, exact split, destination checks and durable transaction identity')
        # Exit the disposable writer abruptly during an uncommitted deletion.
        crashed = subprocess.run([sys.executable, '-IB', '-c', """
import os, sqlite3, sys
db = sqlite3.connect(sys.argv[1])
db.execute('PRAGMA cache_size=1')
db.execute('BEGIN IMMEDIATE')
if db.execute('DELETE FROM payments').rowcount == 1:
    os._exit(23)
""", str(path)], timeout=10)
        assert_equal(crashed.returncode, 23)
        # Reopen the database before dispatch. Deliberately discard the node's reply.
        with closing(sqlite3.connect(path)) as db:
            assert_equal(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            stored = receipt(db, digest)
            stages.append(stored.inspect()['status'])
            assert_equal(stages, ['prepared'])
            assert_equal(stored.lookup()[:3], (coinbase, txid, raw))
            treasury.sendrawtransaction(stored.lookup()[2])
        self.log.info('PASS interrupted journal deletion recovered the exact original payment')
        self.sync_mempools(wait=0.05)
        self.restart_node(2)
        connect_nodes(treasury, verifier)
        connect_nodes(treasury, left)
        wait_until(lambda: treasury.getconnectioncount() >= 2)
        self.sync_blocks(wait=0.05)

        def verify(stage, block=None):
            with closing(sqlite3.connect(path)) as db:
                record = receipt(db, digest)
                state = record.inspect()
                assert_equal(state['status'], stage)
                stages.append(state['status'])
                assert_equal(state['confirmation'], block)
                assert_equal(state['txid'], txid)
                assert_equal(record.record(raw), txid)
                assert_equal(record.inspect(), state)
                assert_equal(db.execute('SELECT COUNT(*) FROM payments').fetchone()[0], 1)
                assert_equal(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            for n, addr, value in zip((left, right, treasury), addresses, amounts):
                assert_equal(units(n.getreceivedbyaddress(addr, 1)), value if block else 0)
            return state

        verify('pending')
        self.log.info('PASS discarded reply and wallet restart reconciled without creating another transaction')
        old_tip, = left.generatetoaddress(1, miner)
        self.sync_blocks(wait=0.05)
        verify('confirmed', old_tip)
        verifier.invalidateblock(old_tip)
        with closing(sqlite3.connect(path)) as db:
            check = receipt(db, digest)
            withheld('different observers', check.inspect)
            withheld('different observers', check.record, raw)
            assert_equal(check.lookup()[:3], (coinbase, txid, raw))
        self.log.info('PASS conflicting observer tips withheld settlement and preserved the payment')
        for node in self.nodes:
            if node is not verifier:
                node.invalidateblock(old_tip)
        self.sync_blocks(wait=0.05)
        self.sync_mempools(wait=0.05)
        verify('pending')
        replacement, = right.generatetoaddress(1, right.getnewaddress())
        assert replacement != old_tip
        self.sync_blocks(wait=0.05)
        verify('confirmed', replacement)
        for n in self.nodes:
            assert_equal(n.getblock(replacement)['tx'].count(txid), 1)
        assert_equal(units(-treasury.gettransaction(txid)['fee']), terms.transfer_cost)
        self.log.info('PASS confirmation reversal removed both credits and reconfirmed exactly once')
        # Prove that a beneficiary can spend the actual payment output.
        coin, = right.listunspent(1, 9999999, [addresses[1]])
        assert_equal(coin['txid'], txid)
        received = left.getnewaddress()
        spend_cost = 1500
        spend = right.createrawtransaction([dict(txid=txid, vout=coin['vout'])],
                                            {received: coins(amounts[1]-spend_cost)})
        move = right.sendrawtransaction(right.signrawtransactionwithwallet(spend)['hex'])
        self.sync_mempools(wait=0.05)
        left.generatetoaddress(1, miner)
        self.sync_blocks(wait=0.05)
        assert_equal(left.gettransaction(move)['confirmations'], 1)
        assert_equal(units(left.getreceivedbyaddress(received)), amounts[1]-spend_cost)
        assert_equal(right.listunspent(1, 9999999, [addresses[1]]), [])
        state = verify('confirmed', replacement)
        with closing(sqlite3.connect(path)) as db:
            count, = db.execute('SELECT COUNT(*) FROM payments').fetchone()
            shares, candidates = db.execute('SELECT COUNT(*), SUM(candidate) FROM shares').fetchone()
        assert_equal((count, shares, candidates), (1, 4, 2))
        assert_equal(stages, ['prepared', 'pending', 'confirmed', 'pending', 'confirmed', 'confirmed'])
        assert_equal(server.getblockcount(), 204)
        assert_equal(len({node.gettxoutsetinfo()['hash_serialized_3'] for node in self.nodes}), 1)
        self.log.info('PASS recipient spent the confirmed output, five nodes matched, receipt remained confirmed')
        self.log.info('SETTLEMENT %s', json.dumps(dict(state, genesis=server.getblockhash(0),
                      hardware=False, provider=False, network='meglabitreg', synthetic_terms=True,
                      fee_bps=terms.fee_bps, minimum=terms.minimum, block=digest, orphan=orphan,
                      coinbase=coinbase, previous_confirmation=old_tip, spend=move, spend_fee=spend_cost,
                      spent_to=amounts[1]-spend_cost, payment_count=count, height=server.getblockcount(),
                      stages=stages, shares=shares, candidates=candidates, reward_height=102,
                      crash_rollback=True, disagreement_held=True)))


if __name__ == '__main__':
    Settlement().main()
