#!/usr/bin/env python3
"""Disposable native regtest history for the private explorer. No wallet files exported."""
from contextlib import closing
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import socket
import sqlite3
import sys
import time

from test_framework.test_framework import BitcoinTestFramework, SkipTest
from test_framework.util import assert_equal

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'contrib/meglabit/staging'))
from history import History, Observation, read, script_for, verify_history
from index import GENESIS


def sample(node):
    return Observation(node.getblockhash(0), node.getblockcount(), node.getbestblockhash(),
                       int(time.time()), frozenset(node.getrawmempool()))


class Explorer(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 3
        self.setup_clean_chain = True
        self.bind_to_localhost_only = False
        self.extra_args = [['-bind=127.0.0.1', '-rpcbind=127.0.0.1', '-rpcallowip=127.0.0.1',
                            '-connect=0'] for _ in range(3)]
        self.extra_args[-1].append('-disablewallet')

    def add_options(self, parser):
        parser.add_argument('--export-dir')

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()
        if not __debug__ or socket.if_nameindex() != [(1, 'lo')]:
            raise SkipTest('Use a disposable loopback-only network namespace')

    def run_test(self):
        folder = Path(self.options.export_dir or self.options.tmpdir)
        db = folder/'history.sqlite'
        assert folder.is_dir() and not db.exists() and not (folder/'sample.json').exists()
        payer, receiver, node = self.nodes
        assert_equal(node.getblockhash(0), GENESIS)
        miner = payer.getnewaddress()
        target = receiver.getnewaddress()
        payer.generatetoaddress(120, miner)
        self.sync_blocks(wait=0.05)
        # Give the preview an actual mix of payment and coinbase transactions.
        for count in (2, 1, 3, 1, 4, 2, 1, 2):
            for i in range(count):
                payer.sendtoaddress(target, Decimal('0.125') * (1+i))
            payer.generatetoaddress(1, miner)
        self.sync_blocks(wait=0.05)
        store = History(db)
        with closing(store.db):
            old = store.sync(node)
            state = sample(node)
            assert_equal(state.tip, old)
            assert_equal(state.height, 128)
            route = '/v1/blocks?limit=5&offset=0&tip='+old
            assert_equal(read(db, state, route)[1]['next_offset'], 5)
            # Avoid flaky tests when a random parent ID sorts near zero. Only
            # submit the selected pair to the disposable regtest mempool.
            for _ in range(100):
                parent_address = payer.getnewaddress()
                raw = payer.createrawtransaction([], {parent_address: Decimal('2.00000001')})
                funded = payer.fundrawtransaction(raw)
                signed = payer.signrawtransactionwithwallet(funded['hex'])
                assert signed['complete']
                tx = payer.decoderawtransaction(signed['hex'])
                parent = tx['txid']
                if parent[0] >= '8':
                    break
            else:
                raise AssertionError('Could not select a parent for the ordering test')
            assert_equal(payer.sendrawtransaction(signed['hex']), parent)
            n, = [o['n'] for o in tx['vout'] if o['scriptPubKey']['hex'] == script_for(parent_address)]
            for locktime in range(100):
                raw = payer.createrawtransaction([dict(txid=parent, vout=n)],
                                                 {target: Decimal('1.99999782')}, locktime)
                signed = payer.signrawtransactionwithwallet(raw)
                assert signed['complete']
                child = payer.decoderawtransaction(signed['hex'])['txid']
                if child < parent:
                    break
            else:
                raise AssertionError('Could not make child-first fixture')
            assert_equal(payer.sendrawtransaction(signed['hex']), child)
            self.sync_all()
            child_path = '/v1/transactions/'+child
            assert_equal(read(db, sample(node), child_path)[1]['status'], 'unconfirmed')
            payer.generatetoaddress(1, miner)
            self.sync_blocks(wait=0.05)
            now = sample(node)
            actual = node.getblock(now.tip)['tx']
            assert actual.index(child) < actual.index(parent)
            assert_equal(read(db, now, route)[0], 503)
            assert_equal(store.sync(node), now.tip)
            assert_equal(store.sync(node), now.tip)
            assert_equal(read(db, now, route)[0], 409)
            assert_equal(read(db, now, '/v1/blocks?tip=x')[0], 400)
            record = read(db, now, child_path)[1]
            assert_equal(record['inputs']['items'][0]['prev'], parent)
            assert_equal(record['outputs']['items'][0]['address'], target)
            assert_equal(record['fee_atomic'], '219')
            assert_equal(read(db, now, '/v1/addresses/'+parent_address)[1]['balance_atomic'], '0')
            assert_equal(read(db, now, '/v1/addresses/'+target)[1]['balance_atomic'],
                         str(int(receiver.getbalance()*100000000)))
            assert_equal(store.db.execute('SELECT COUNT(*) FROM blocks').fetchone()[0], 130)
            assert_equal(store.db.execute('SELECT COUNT(*) FROM txs').fetchone()[0], 148)
            # A missing payment block can leave the genesis and final hash unchanged.
            activity = '/v1/addresses/'+target
            expected = read(db, now, activity)[1]
            with store.db:
                assert_equal(store.db.execute('DELETE FROM blocks WHERE height=125').rowcount, 1)
            for path in ('/readyz', '/v1/tip', '/v1/transactions', activity):
                code, body = read(db, now, path)
                assert_equal(code, 503)
                assert 'balance_atomic' not in body
            assert_equal(store.sync(node), now.tip)
            assert_equal(read(db, now, activity)[1], expected)
            assert_equal(read(db, now, child_path)[1], record)
            self.log.info('PASS hidden balance with missing block 125, complete history recovered at the same tip')
            with store.db:
                assert_equal(store.db.execute('UPDATE outputs SET value=value+1 WHERE txid=? AND n=0',
                                              (child,)).rowcount, 1)
                assert_equal(store.db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            assert_equal(read(db, now, activity)[0], 503)
            assert_equal(read(db, now, child_path)[0], 503)
            assert_equal(store.sync(node), now.tip)
            assert_equal(read(db, now, activity)[1], expected)
            assert_equal(read(db, now, child_path)[1], record)
            self.log.info('PASS committed one-unit edit withheld until resync, balance and fee restored')
            # Disconnect and reattach the child-first block on the index node.
            node.invalidateblock(now.tip)
            assert_equal(store.sync(node), old)
            assert_equal(read(db, now, child_path)[0], 503)
            assert_equal(read(db, state, child_path)[1]['status'], 'orphaned')
            assert_equal(read(db, state, '/v1/addresses/'+target)[1]['balance_atomic'], '350000000')
            assert not store.db.execute('SELECT 1 FROM spends WHERE prev=?', (parent,)).fetchone()
            node.reconsiderblock(now.tip)
            assert_equal(store.sync(node), now.tip)
            now = sample(node)
            assert_equal(read(db, now, child_path)[1], record)
            assert_equal(read(db, now, '/v1/addresses/'+target)[1]['balance_atomic'],
                         str(int(receiver.getbalance()*100000000)))
            before = store.db.total_changes
            # An actually missing outpoint must still roll back the entire transaction.
            try:
                with store.db:
                    store.db.execute('PRAGMA defer_foreign_keys=ON')
                    store.db.execute('UPDATE spends SET prev=? WHERE txid=?', ('e'*64, child))
            except sqlite3.IntegrityError:
                assert store.db.total_changes > before
            else:
                raise AssertionError('Missing previous output was accepted')
            assert_equal(read(db, now, child_path)[1], record)
            assert not store.db.execute('PRAGMA foreign_key_check').fetchall()
            assert_equal(store.db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            for sql, error in [
                    ('UPDATE outputs SET value=value+1 WHERE txid=? AND n=0', 'output mismatch at height 129'),
                    ('DELETE FROM blocks WHERE hash=?', 'block mismatch at height 129')]:
                try:
                    changed = store.db.execute(sql, (child if sql.startswith('UPDATE') else now.tip,))
                    assert_equal(changed.rowcount, 1)
                    assert_equal(store.db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
                    verify_history(store.db, node)
                except ValueError as exc:
                    assert str(exc).startswith(error), exc
                else:
                    raise AssertionError('Logical damage was accepted')
                finally:
                    store.db.rollback()
            store.db.execute('BEGIN')
            counts = verify_history(store.db, node)
            store.db.rollback()
            summary = dict(genesis=GENESIS, height=now.height, tip=now.tip, observed=now.observed,
                           miner=miner, recipient=target, parent=parent, payment=child,
                           prior=old, balance=str(int(receiver.getbalance()*100000000)), counts=counts)
        summary['history_sha256'] = sha256(db.read_bytes()).hexdigest()
        (folder/'sample.json').write_text(json.dumps(summary, sort_keys=True))
        self.log.info('PASS native child-first ordering, missing prevout rollback, replay, stale index and pagination')
        self.log.info('PASS 130 canonical blocks, 148 transactions, confirmed payment fee 219, wallet and index agree')
        self.log.info('PASS removal and reattachment of the child-first block, spent references and balances')
        self.log.info('PASS source comparison, one-unit discrepancy and missing block detected, restored history %s', counts)


if __name__ == '__main__':
    Explorer().main()
