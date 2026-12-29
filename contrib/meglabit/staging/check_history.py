"""Read the private history prototype through a real three-node regtest fork."""
from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote

from history import History, Observation, cashaddr, read
from index import Index
from check_explorer_reorg import Reader, run


def observation(node):
    rpc = node.rpc
    return Observation(rpc('getblockhash', 0), rpc('getblockcount'), rpc('getbestblockhash'),
                       int(time.time()), frozenset(rpc('getrawmempool')))


def transaction(txid):
    return '/v1/transactions/' + txid


def address(value):
    return '/v1/addresses/' + quote(value, safe='')


class Drill:
    def __init__(self, root):
        self.db = root/'history.sqlite'
        self.rebuilt = root/'clean.sqlite'
        self.query_count = 0
        self.seen = None

    def get(self, path, code=200, *, state=None, db=None, method='GET'):
        result, data = read(db or self.db, state or self.seen, path, method)
        assert result == code, (path, result, data)
        self.query_count += 1
        json.dumps(data, allow_nan=False)
        return data

    def update(self, node):
        self.seen = observation(node)
        idx = History(self.db)
        with closing(idx.db):
            assert idx.db.execute('PRAGMA integrity_check').fetchone() == ('ok',)
            for _ in range(2):
                assert idx.sync(Reader(node)) == self.seen.tip
            assert not idx.db.execute('PRAGMA foreign_key_check').fetchall()
        assert self.get('/readyz')['ready']
        assert self.get('/v1/tip')['indexed_height'] == self.seen.height

    def pending(self, node, tx, recipient, sender, miner):
        self.recipient, self.sender, self.miner = address(recipient), address(sender), address(miner)
        self.seen = observation(node)
        assert read(self.db, None, '/readyz')[0] == 503
        self.get('/healthz')
        self.get('/readyz', 503)
        self.get('/v1/tip', 503)
        self.update(node)
        assert self.get(transaction(tx))['status'] == 'unconfirmed'
        assert self.get(self.sender)['balance_atomic'] == '2500000000'
        self.get(self.recipient, 404)
        self.get(transaction('f'*64), 404)
        self.get('/v1/blocks/0', 405, method='POST')
        self.get('/'+'x'*512, 414)
        for key in ('wrong', '0?limit=0', '0?limit=51', '0?offset=-1', '0?limit=1&limit=2',
                    '0?bad=1', '0?offset=1&limit=2&bad=1', '%2F', '%FF', '1#fragment'):
            self.get('/v1/blocks/'+key, 400)
        self.get('/v1/blocks/999', 404)
        self.get(transaction('xyz'), 400)
        _, kind, payload = cashaddr.decode(sender)
        wrong = cashaddr.encode_full('meglabit', kind, payload)
        token = cashaddr.encode_full('meglabitreg', kind+2, payload)
        assert self.get(address(token)) == self.get(self.sender) == self.get(address(sender.upper()))
        for key in (address(wrong), self.sender.replace('%3A', '%253A'), address(sender[0].upper()+sender[1:]),
                    address(sender[:-1]+('q' if sender[-1] != 'q' else 'p')), address(sender.split(':')[1])):
            self.get(key, 400)
        for stale in (replace(self.seen, observed=0), replace(self.seen, genesis='f'*64),
                      replace(self.seen, height=0), replace(self.seen, tip='0'*64)):
            assert not self.get('/readyz', 503, state=stale)['ready']
            self.get(self.sender, 503, state=stale)
        print('PASS pending payment, network and checksum rejection, page bounds and stale states', flush=True)

    def competing(self, node, tx, winner):
        rival = observation(node)
        assert rival.height == self.seen.height == 102 and rival.tip != self.seen.tip
        self.get(self.recipient, 503, state=rival)
        # Force a failure after the old branch is deleted, before the commit.
        idx = History(self.db)
        with closing(idx.db):
            changing = Reader(node)
            changing.getbestblockhash = lambda: self.seen.tip
            try:
                idx.sync(changing)
            except RuntimeError as exc:
                assert str(exc) == 'tip changed during synchronization'
            else:
                raise AssertionError('accepted changed tip')
        assert self.get(self.recipient)['balance_atomic'] == '100000001'
        self.get(transaction(winner), 404)
        # Terminate a separate writer during a real spill to disk, without close or commit.
        child = subprocess.run([sys.executable, '-IB', '-c', """
import os, sqlite3, sys
db = sqlite3.connect(sys.argv[1])
db.execute('PRAGMA foreign_keys=ON')
db.execute('PRAGMA cache_size=2')
db.execute('BEGIN IMMEDIATE')
db.execute('DELETE FROM blocks WHERE height>=1')
assert db.execute('SELECT COUNT(*) FROM blocks').fetchone() == (1,)
os._exit(23)
""", str(self.db)], timeout=10)
        assert child.returncode == 23 and Path(str(self.db)+'-journal').stat().st_size > 512
        with closing(History(self.db).db) as recovered:
            assert recovered.execute('PRAGMA integrity_check').fetchone() == ('ok',)
            assert not recovered.execute('PRAGMA foreign_key_check').fetchall()
        assert self.get(self.recipient)['balance_atomic'] == '100000001'
        assert self.get('/v1/tip')['indexed_hash'] == self.seen.tip
        print('PASS abrupt writer exit, journal recovery and previous balance', flush=True)
        old_tip = self.seen.tip
        self.update(node)
        self.get('/v1/blocks/'+old_tip, 404)
        assert self.get(transaction(tx))['status'] == 'orphaned'
        assert self.get(transaction(winner))['confirmations'] == 1
        self.get(self.recipient, 404)
        print('PASS interrupted write rollback, equal-height replacement and displaced payment', flush=True)

    def observe(self, node, height, tx, winner):
        self.update(node)
        assert self.seen.height == height
        block = self.get('/v1/blocks/102')
        assert block == self.get('/v1/blocks/'+block['hash'])
        coinbase, confirmed = block['items']
        assert confirmed == (winner or tx)
        first = self.get('/v1/blocks/102?limit=1')
        assert first['items'] == [coinbase] and first['next_offset'] == 1
        assert self.get('/v1/blocks/102?limit=1&offset=1')['items'] == [confirmed]
        assert self.get(transaction(coinbase))['fee_atomic'] is None
        details = self.get(transaction(confirmed))
        assert details['status'] == 'confirmed' and details['confirmations'] == height-101
        assert details['inputs']['items'][0]['value_atomic'] == '2500000000'
        assert int(details['fee_atomic']) + int(details['total_atomic']) == 2500000000
        sender = self.get(self.sender)
        assert sender['balance_atomic'] == '0'
        assert [item['delta_atomic'] for item in sender['items']] == ['-2500000000', '2500000000']
        assert self.get(transaction(sender['items'][1]['txid']))['outputs']['items'][0]['spent_by'] == confirmed
        a = self.get(self.miner+'?limit=50')
        b = self.get(self.miner+'?limit=50&offset=50')
        assert a['next_offset'] == 50 and b['next_offset'] == 100
        assert len({e['txid'] for e in a['items']+b['items']}) == 100
        if height == 102:
            assert self.get(self.recipient)['balance_atomic'] == '100000001'
            assert int(details['fee_atomic']) > 0
        else:
            self.get(self.recipient, 404)
            assert self.get(transaction(tx))['status'] == 'orphaned'
            assert details['fee_atomic'] == '10000'
        if height == 104:
            clean = History(self.rebuilt)
            with closing(clean.db):
                assert clean.sync(Reader(node)) == self.seen.tip
            for target in (self.sender, self.miner, self.miner+'?offset=100',
                           '/v1/blocks/102', transaction(winner), '/v1/tip'):
                assert self.get(target) == self.get(target, db=self.rebuilt)
            self.get(transaction(tx), 404, db=self.rebuilt)
            print('PASS canonical history, fees and spent outputs match a clean rebuild after restart', flush=True)
        print('PASS history at height', height, flush=True)


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        compact = root/'compact.sqlite'
        with closing(Index(compact).db):
            pass
        try:
            History(compact)
        except ValueError:
            pass
        else:
            raise AssertionError('opened a compact database')
        drill = Drill(root)
        run(root/'Linux', False, observe=drill.observe, pending=drill.pending, competing=drill.competing)
        print('PASS', drill.query_count, 'read contract checks')
