"""Private regtest read contract. No HTTP listener, RPC client or wallet access."""
from contextlib import closing, nullcontext
from dataclasses import dataclass
from pathlib import Path
import re
import sqlite3
import sys
import time
from urllib.parse import parse_qsl, unquote

from index import GENESIS, Index, atomic, complete_range, synchronized

sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'test/functional'))
from test_framework import cashaddr


@dataclass(frozen=True)
class HistoryNetwork:
    genesis: str
    prefix: str
    application_id: int


REGTEST = HistoryNetwork(GENESIS, 'meglabitreg', 0x4d424831)
MAINNET = HistoryNetwork(
    '00098df3e73f8f072486ce57ec71ee69a8f6e0fe0311f9bffdb63a266b54df80',
    'meglabit', 0x4d42484d,
)


class History(Index):
    """Use a separate fresh file. The compact renderer has no historical inputs."""
    def __init__(self, path, *, network=REGTEST):
        if network not in (REGTEST, MAINNET):
            raise ValueError('unsupported history network')
        self.genesis = network.genesis
        path = Path(path)
        if path.exists():
            # The writer must be able to roll back a hot journal after a crash.
            with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=rw', uri=True)) as db:
                if db.execute('PRAGMA application_id').fetchone() != (network.application_id,):
                    raise ValueError('Use a dedicated history database')
        super().__init__(path)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS positions(
              txid TEXT PRIMARY KEY REFERENCES txs ON DELETE CASCADE, pos INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS spends(
              txid TEXT NOT NULL REFERENCES txs ON DELETE CASCADE,
              n INTEGER NOT NULL, prev TEXT NOT NULL, vout INTEGER NOT NULL,
              PRIMARY KEY(txid,n), UNIQUE(prev,vout),
              FOREIGN KEY(prev,vout) REFERENCES outputs(txid,n) ON DELETE CASCADE);
            CREATE TABLE IF NOT EXISTS displaced(txid TEXT PRIMARY KEY);
            CREATE TRIGGER IF NOT EXISTS orphan BEFORE DELETE ON txs BEGIN
              INSERT OR IGNORE INTO displaced VALUES(OLD.txid);
            END;
        """)
        self.db.execute(f'PRAGMA application_id = {network.application_id}')
        self.track(('positions', 'spends'))

    def reset(self, db):
        db.execute('DELETE FROM spends')
        db.execute('DELETE FROM positions')
        super().reset(db)

    def add_transaction(self, db, height, position, tx):
        if position == 0:
            # CTOR orders by transaction ID. A spend may precede its parent.
            # Check all outpoints at commit, including for older history files.
            db.execute('PRAGMA defer_foreign_keys=ON')
        super().add_transaction(db, height, position, tx)
        txid = tx['txid']
        db.execute('DELETE FROM displaced WHERE txid=?', (txid,))
        db.execute('INSERT INTO positions VALUES(?,?)', (txid, position))
        if position == 0:
            if len(tx['vin']) != 1 or 'coinbase' not in tx['vin'][0]:
                raise ValueError('missing coinbase')
            return
        if not tx['vin']:
            raise ValueError('missing inputs')
        db.executemany('INSERT INTO spends VALUES(?,?,?,?)', [
            (txid, n, item['txid'], item['vout']) for n, item in enumerate(tx['vin'])])


@dataclass(frozen=True)
class Observation:
    genesis: str
    height: int
    tip: str
    observed: int
    mempool: frozenset


def verify_history(db, node):
    """Compare a bounded canonical snapshot with the regtest node under a read transaction."""
    if not db.in_transaction:
        raise ValueError('begin a transaction before verifying history')
    tip = node.getbestblockhash()
    height = node.getblockcount()
    if node.getblockhash(0) != GENESIS or not 0 <= height <= 1000:
        raise ValueError('expected a small private regtest snapshot')
    if db.execute('PRAGMA foreign_key_check').fetchone():
        raise ValueError('unresolved history reference')
    counts = dict(blocks=0, txs=0, outputs=0, spends=0, positions=0)
    for h in range(height+1):
        digest = node.getblockhash(h)
        block = node.getblock(digest, 2)
        header = db.execute('SELECT hash,time FROM blocks WHERE height=?', (h,)).fetchone()
        if header != (digest, block['time']):
            raise ValueError(f'block mismatch at height {h}')
        counts['blocks'] += 1
        for pos, tx in enumerate(block['tx']):
            key = (tx['txid'],)
            location = db.execute('SELECT height,pos FROM txs JOIN positions USING(txid) WHERE txid=?',
                                  key).fetchone()
            if location != (h, pos):
                raise ValueError(f'transaction mismatch at height {h}, position {pos}')
            counts['txs'] += 1
            counts['positions'] += 1
            expected = [(out['n'], atomic(out['value']), out['scriptPubKey']['hex']) for out in tx['vout']]
            found = db.execute('SELECT n,value,script FROM outputs WHERE txid=? ORDER BY n', key)
            if found.fetchall() != expected:
                raise ValueError(f'output mismatch at height {h}, position {pos}')
            counts['outputs'] += len(expected)
            expected = [(i, v['txid'], v['vout']) for i, v in enumerate(tx['vin']) if 'coinbase' not in v]
            found = db.execute('SELECT n,prev,vout FROM spends WHERE txid=? ORDER BY n', key)
            if found.fetchall() != expected:
                raise ValueError(f'input mismatch at height {h}, position {pos}')
            counts['spends'] += len(expected)
    for table, size in counts.items():
        if db.execute('SELECT COUNT(*) FROM '+table).fetchone() != (size,):
            raise ValueError('unexpected extra entries in '+table)
    if tip != node.getbestblockhash() or digest != tip:
        raise ValueError('chain changed during verification')
    return counts


def script_for(address, network=REGTEST):
    if not re.fullmatch(r'[A-Za-z0-9]+:[a-zA-Z0-9]{42,124}', address):
        raise ValueError('invalid address')
    prefix, kind, payload = cashaddr.decode(address)
    if prefix.lower() != network.prefix:
        raise ValueError('wrong network')
    if kind in (cashaddr.PUBKEY_TYPE, cashaddr.TOKEN_PUBKEY_TYPE):
        if len(payload) == 20:
            return '76a914' + payload.hex() + '88ac'
    elif len(payload) == 20:
        return 'a914' + payload.hex() + '87'
    elif len(payload) == 32:
        return 'aa20' + payload.hex() + '87'
    raise ValueError('unsupported address size')


def address_for(script, network=REGTEST):
    """Render the standard cash address of a locking script, never a payment URI."""
    for prefix, size, suffix, kind in (('76a914', 40, '88ac', cashaddr.PUBKEY_TYPE),
                                       ('a914', 40, '87', cashaddr.SCRIPT_TYPE),
                                       ('aa20', 64, '87', cashaddr.SCRIPT_TYPE)):
        if re.fullmatch(prefix + '[0-9a-f]{' + str(size) + '}' + suffix, script):
            return cashaddr.encode_full(network.prefix, kind, bytes.fromhex(script[len(prefix):-len(suffix)]))
    return None


def pagination(query):
    params = parse_qsl(query, keep_blank_values=True, strict_parsing=True, max_num_fields=3)
    options = dict(params)
    if len(options) != len(params):
        raise ValueError('duplicate parameters')
    tip = options.pop('tip', None)
    if tip is not None and not re.fullmatch('[0-9a-f]{64}', tip):
        raise ValueError('invalid snapshot tip')
    if (set(options) - {'limit', 'offset'} or
            any(not re.fullmatch(r'[0-9]{1,6}', v) for v in options.values())):
        raise ValueError('invalid page')
    limit, offset = int(options.get('limit', 20)), int(options.get('offset', 0))
    if not 1 <= limit <= 50:
        raise ValueError('invalid page size')
    return limit, offset, tip


def page(rows, limit, offset):
    return dict(items=rows[:limit], next_offset=offset+limit if len(rows) > limit else None)


def address_view(db, address, height, limit, offset, network):
    script = script_for(address, network)
    balance = db.execute("""SELECT SUM(o.value) FROM outputs o
        LEFT JOIN spends s ON s.prev=o.txid AND s.vout=o.n
        WHERE o.script=? AND s.txid IS NULL""", (script,)).fetchone()[0]
    rows = db.execute("""WITH flows(txid,delta) AS (
        SELECT txid,value FROM outputs WHERE script=?
        UNION ALL
        SELECT s.txid,-o.value FROM outputs o JOIN spends s ON s.prev=o.txid AND s.vout=o.n
        WHERE o.script=?)
        SELECT t.txid,t.height,SUM(delta) FROM flows f JOIN txs t ON f.txid=t.txid
        JOIN positions p ON t.txid=p.txid GROUP BY t.txid
        ORDER BY t.height DESC,p.pos DESC LIMIT ? OFFSET ?""",
        (script, script, limit+1, offset)).fetchall()
    if balance is None and not rows and not db.execute(
            'SELECT 1 FROM outputs WHERE script=? LIMIT 1', (script,)).fetchone():
        return 404, dict(error='unknown address')
    items = [dict(txid=txid, height=h, confirmations=height-h+1, delta_atomic=str(amount))
             for txid, h, amount in rows]
    return 200, dict(balance_atomic=str(balance or 0), address=address_for(script, network),
                     **page(items, limit, offset))


def recent(db, height, limit, offset):
    # Restrict the block range before computing transaction counts.
    rows = db.execute("""SELECT b.height,b.hash,b.time,
        (SELECT COUNT(*) FROM txs WHERE height=b.height)
        FROM blocks b WHERE b.height<=? ORDER BY b.height DESC LIMIT ?""",
        (height-offset, limit+1))
    items = [dict(height=h, hash=digest, time=stamp, transactions=count, confirmations=height-h+1)
             for h, digest, stamp, count in rows]
    return 200, page(items, limit, offset)


def transactions(db, height, limit, offset):
    rows = db.execute("""SELECT t.txid,t.height,b.time,p.pos,
        (SELECT SUM(o.value) FROM outputs o WHERE o.txid=t.txid)
        FROM txs t JOIN positions p ON p.txid=t.txid JOIN blocks b ON b.height=t.height
        ORDER BY t.height DESC, p.pos DESC LIMIT ? OFFSET ?""", (limit+1, offset))
    items = [dict(txid=txid, height=h, time=stamp, coinbase=pos == 0,
                  total_atomic=str(value), confirmations=height-h+1)
             for txid, h, stamp, pos, value in rows]
    return 200, page(items, limit, offset)


def block_view(db, key, height, limit, offset):
    if re.fullmatch('[0-9]{1,9}', key):
        row = db.execute('SELECT * FROM blocks WHERE height=?', (int(key),)).fetchone()
    elif re.fullmatch('[a-fA-F0-9]{64}', key):
        row = db.execute('SELECT * FROM blocks WHERE hash=?', (key.lower(),)).fetchone()
    else:
        raise ValueError('invalid block')
    if not row:
        return 404, dict(error='unknown block')
    items = [r[0] for r in db.execute("""SELECT t.txid FROM txs t JOIN positions p
        ON t.txid=p.txid WHERE t.height=? ORDER BY p.pos LIMIT ? OFFSET ?""",
        (row[0], limit+1, offset))]
    return 200, dict(height=row[0], hash=row[1], time=row[2], canonical=True,
                     confirmations=height-row[0]+1, **page(items, limit, offset))


def transaction_view(db, txid, observation, limit, offset, network):
    if not re.fullmatch('[a-fA-F0-9]{64}', txid):
        raise ValueError('invalid transaction')
    txid = txid.lower()
    row = db.execute("""SELECT t.height,b.hash,p.pos FROM txs t JOIN blocks b USING(height)
        JOIN positions p USING(txid) WHERE t.txid=?""", (txid,)).fetchone()
    if not row:
        if txid in observation.mempool:
            return 200, dict(txid=txid, status='unconfirmed', confirmations=0)
        if db.execute('SELECT 1 FROM displaced WHERE txid=?', (txid,)).fetchone():
            return 200, dict(txid=txid, status='orphaned', confirmations=0)
        return 404, dict(error='unknown transaction')
    args = (txid, limit+1, offset)
    inputs = [dict(prev=prev, vout=n, value_atomic=str(value), address=address_for(script, network))
              for prev, n, value, script in db.execute(
        """SELECT s.prev,s.vout,o.value,o.script FROM spends s JOIN outputs o
           ON s.prev=o.txid AND s.vout=o.n WHERE s.txid=? ORDER BY s.n LIMIT ? OFFSET ?""", args)]
    outputs = [dict(n=n, value_atomic=str(value), spent_by=spend, address=address_for(script, network),
                    data=script.startswith('6a')) for n, value, spend, script in db.execute(
        """SELECT o.n,o.value,s.txid,o.script FROM outputs o LEFT JOIN spends s
           ON s.prev=o.txid AND s.vout=o.n WHERE o.txid=? ORDER BY o.n LIMIT ? OFFSET ?""", args)]
    total, = db.execute('SELECT SUM(value) FROM outputs WHERE txid=?', (txid,)).fetchone()
    fee = None
    if row[2]:
        paid, = db.execute("""SELECT SUM(o.value) FROM spends s JOIN outputs o
            ON s.prev=o.txid AND s.vout=o.n WHERE s.txid=?""", (txid,)).fetchone()
        if paid is None or paid < total:
            raise sqlite3.DatabaseError('inconsistent prevouts')
        fee = str(paid-total)
    return 200, dict(txid=txid, status='confirmed', height=row[0], block=row[1],
                     confirmations=observation.height-row[0]+1, coinbase=row[2] == 0,
                     inputs=page(inputs, limit, offset), outputs=page(outputs, limit, offset),
                     total_atomic=str(total), fee_atomic=fee)


def read(path, observation, target, method='GET', *, network=REGTEST):
    """Evaluate one raw request target in a consistent, read-only SQLite transaction."""
    return _read_at(path, observation, target, method, int(time.time()), network=network)


def _read_at(path, observation, target, method, checked_at, snapshot=None, *, network=REGTEST):
    if method != 'GET':
        return 405, dict(error='read only')
    if len(target) > 512:
        return 414, dict(error='request too long')
    if '#' in target or not target.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in target):
        return 400, dict(error='malformed request')
    if target == '/healthz':
        return 200, dict(healthy=True)
    if (not isinstance(observation, Observation) or type(observation.height) is not int
            or type(observation.observed) is not int or not isinstance(observation.mempool, frozenset)
            or not isinstance(observation.tip, str) or not re.fullmatch('[0-9a-f]{64}', observation.tip)):
        return 503, dict(error='node observation unavailable')
    try:
        connection = nullcontext(snapshot) if snapshot is not None else closing(
            sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro', uri=True, timeout=0.5))
        with connection as db:
            if snapshot is None:
                db.execute('BEGIN')
            if db.execute('PRAGMA application_id').fetchone() != (network.application_id,):
                raise sqlite3.DatabaseError('wrong index')
            index = db.execute('SELECT height,hash FROM blocks ORDER BY height DESC LIMIT 1').fetchone()
            origin = db.execute('SELECT hash FROM blocks WHERE height=0').fetchone()
            ready = bool(index and origin == (network.genesis,) and observation.genesis == network.genesis
                         and index == (observation.height, observation.tip)
                         and complete_range(db, observation.height)
                         and synchronized(db, observation.tip, allow_legacy=snapshot is not None)
                         and -5 <= checked_at-observation.observed <= 120)
            if target in ('/v1/tip', '/readyz'):
                info = dict(ready=ready, network=network.prefix, observed=observation.observed,
                            height=observation.height, hash=observation.tip,
                            indexed_height=index[0] if index else None, indexed_hash=index[1] if index else None)
                return (200 if ready else 503), info
            if not ready:
                return 503, dict(error='index unavailable')
            route, _, query = target.partition('?')
            limit, offset, tip = pagination(query)
            if tip is not None and tip != index[1]:
                return 409, dict(error='chain changed')
            if route == '/v1/blocks':
                return recent(db, index[0], limit, offset)
            if route == '/v1/transactions':
                return transactions(db, index[0], limit, offset)
            match = re.fullmatch('/v1/(blocks|transactions|addresses)/([^/]+)', route)
            if not match:
                return 404, dict(error='unknown route')
            family, key = match.groups()
            key = unquote(key, encoding='ascii', errors='strict')
            if family == 'blocks':
                return block_view(db, key, index[0], limit, offset)
            if family == 'transactions':
                return transaction_view(db, key, observation, limit, offset, network)
            return address_view(db, key, index[0], limit, offset, network)
    except ValueError:
        return 400, dict(error='malformed identifier or page')
    except (OSError, sqlite3.Error):
        return 503, dict(error='index unavailable')
