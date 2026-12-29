"""Check exact amounts, index recovery and missing observations on local test data."""
from contextlib import closing
from dataclasses import replace
from decimal import Decimal, localcontext
from pathlib import Path
import random
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from explorer import format_amount
from history import History, Observation, _read_at, address_for, verify_history
from index import GENESIS, atomic


class Amounts(unittest.TestCase):
    def test_boundaries(self):
        for value, expected in [(0, 0), ('0E-1800', 0), ('1e-8', 1), ('0.000000010000', 1),
                                (Decimal('1.00000001'), 100000001), ('20999999.99999999', 2099999999999999),
                                ('21000000.00000000', 2100000000000000)]:
            with self.subTest(value=value), localcontext() as ctx:
                ctx.prec = 6
                self.assertEqual(atomic(value), expected)
                self.assertEqual(format_amount(expected), f'{expected//100000000}.{expected%100000000:08d}')

    def test_invalid_amounts(self):
        for value in ['not money', True, None, '-0.00000001', '21000000.00000001', '0.000000001',
                      '1.00000000000000000000000000001', '21000000.0000000000000000000000000000001',
                      '1e-9999999', '1e9999999', 'Infinity', '-Infinity', 'NaN', 'sNaN']:
            with self.subTest(value=value), self.assertRaises(ValueError):
                atomic(value)

    def test_round_trip(self):
        rng = random.Random(2126)
        for _ in range(1000):
            units = rng.randrange(2100000000000001)
            value = f'{units//100000000}.{units%100000000:08d}'
            self.assertEqual(atomic(value), units)
            with self.assertRaises(ValueError):
                atomic(value+'000000000000000000001')


SCRIPT = '76a914' + 'ab'*20 + '88ac'
ROUTE = '/v1/addresses/' + address_for(SCRIPT)


class Chain:
    """A deterministic read-only source for exercising SQLite, without running a wallet."""
    def __init__(self):
        self.hashes = [GENESIS] + [f'{i:064x}' for i in range(1, 6)]
        self.fail = None

    def getblockcount(self):
        return len(self.hashes)-1

    def getbestblockhash(self):
        return self.hashes[-1]

    def getblockhash(self, height):
        return self.hashes[height]

    def getblock(self, digest, detail):
        h = self.hashes.index(digest)
        if h == self.fail:
            raise RuntimeError('interrupted source')
        output = dict(n=0, value='0.00000001' if h else 0, scriptPubKey=dict(hex=SCRIPT if h else '6a'))
        tx = dict(txid=f'{100+h:064x}', vin=[dict(coinbase='00')], vout=[output])
        return dict(height=h, hash=digest, time=1000+h, previousblockhash=self.hashes[h-1] if h else None, tx=[tx])


class Recovery(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/'history.sqlite'
        self.node = Chain()
        self.store = History(self.path)
        self.addCleanup(self.store.db.close)
        self.tip = self.store.sync(self.node)
        self.seen = Observation(GENESIS, 5, self.tip, 1200, frozenset())

    def read(self, target, seen=None, now=1200):
        return _read_at(self.path, seen or self.seen, target, 'GET', now)

    def check_gap(self):
        self.assertEqual(self.read('/healthz')[0], 200)
        for target in ('/readyz', '/v1/tip', '/v1/blocks', '/v1/transactions', ROUTE):
            status, data = self.read(target)
            self.assertEqual(status, 503, target)
            self.assertNotIn('balance_atomic', data)
            self.assertFalse(data.get('ready'))

    def test_gap_rebuild(self):
        self.assertEqual(self.read(ROUTE)[1]['balance_atomic'], '5')
        for missing in (0, 1, 3, 4, 5):
            with self.store.db as db:
                db.execute('DELETE FROM blocks WHERE height=?', (missing,))
            self.check_gap()
            self.assertEqual(self.store.sync(self.node), self.tip)
            self.assertEqual(self.read(ROUTE)[1]['balance_atomic'], '5')
            with self.store.db as db:
                db.execute('BEGIN')
                self.assertEqual(verify_history(db, self.node)['blocks'], 6)
                self.assertEqual(db.execute('SELECT COUNT(*) FROM displaced').fetchone(), (0,))

    def test_failed_gap_rebuild_is_atomic(self):
        with self.store.db as db:
            db.execute('DELETE FROM blocks WHERE height=2')
        before = list(db.iterdump())
        self.node.fail = 4
        with self.assertRaisesRegex(RuntimeError, 'interrupted source'):
            self.store.sync(self.node)
        self.assertEqual(before, list(db.iterdump()))
        self.check_gap()
        self.node.fail = None
        self.store.sync(self.node)
        self.assertEqual(self.read(ROUTE)[1]['balance_atomic'], '5')

    def test_same_tip_edits_and_failed_repair(self):
        for sql in ('UPDATE outputs SET value=value+1 WHERE value=1',
                    'UPDATE blocks SET time=time+1 WHERE height=1',
                    'DELETE FROM positions WHERE pos=0',
                    'DELETE FROM txs WHERE height=3'):
            with self.subTest(sql=sql):
                # Simulate a separate tool editing the file with foreign keys disabled.
                with closing(sqlite3.connect(self.path)) as writer, writer:
                    writer.execute('PRAGMA foreign_keys=OFF')
                    self.assertGreater(writer.execute(sql).rowcount, 0)
                    self.assertEqual(writer.execute('PRAGMA integrity_check').fetchone(), ('ok',))
                self.check_gap()
                self.node.fail = 3
                with self.assertRaisesRegex(RuntimeError, 'interrupted source'):
                    self.store.sync(self.node)
                self.check_gap()
                self.node.fail = None
                self.store.sync(self.node)
                self.assertEqual(self.read(ROUTE)[1]['balance_atomic'], '5')
                with self.store.db as db:
                    db.execute('BEGIN')
                    self.assertEqual(verify_history(db, self.node)['outputs'], 6)

    def test_uncommitted_edit_preserves_reader(self):
        db = self.store.db
        db.execute('UPDATE outputs SET value=12')
        self.assertEqual(self.read(ROUTE)[1]['balance_atomic'], '5')
        db.rollback()
        self.assertEqual(self.read(ROUTE)[1]['balance_atomic'], '5')

    def test_older_history_requires_refresh(self):
        with self.store.db as db:
            db.execute('DROP TABLE synchronized_tip')
        self.check_gap()
        with closing(History(self.path).db):
            self.check_gap()
        self.store.sync(self.node)
        self.assertEqual(self.read(ROUTE)[1]['balance_atomic'], '5')

    def test_observation(self):
        for changes in (dict(observed=None), dict(observed='1200'), dict(observed=1200.0),
                        dict(height=True), dict(height=5.0), dict(mempool=None), dict(tip=[])):
            with self.subTest(changes=changes):
                for route in ('/readyz', ROUTE):
                    self.assertEqual(self.read(route, replace(self.seen, **changes))[0], 503)
        for now, code in [(1194, 503), (1195, 200), (1320, 200), (1321, 503)]:
            self.assertEqual(self.read(ROUTE, now=now)[0], code)


if __name__ == '__main__':
    unittest.main()
