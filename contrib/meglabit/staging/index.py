"""Local regtest block/transaction index. No RPC credentials or public service."""
import sqlite3
from decimal import Context, Decimal, DecimalException, Inexact, InvalidOperation, Overflow

GENESIS = '7a6e4d7e0a7c97071c2ca945dc5a9be1e8f476171eabdd819b2af84ba1636c39'


def atomic(value):
    # Scaling in the caller's decimal context can round away a fraction of a unit.
    # The maximum valid number of atomic units fits in 16 decimal digits.
    ctx = Context(prec=16, traps=[Inexact, InvalidOperation, Overflow])
    try:
        amount = Decimal(str(value), context=ctx)
        if not amount.is_finite() or not 0 <= amount <= 21000000:
            raise ValueError('invalid MEGB value')
        return int(ctx.to_integral_exact(ctx.scaleb(amount, 8)))
    except DecimalException as exc:
        raise ValueError('invalid MEGB value') from exc


def complete_range(db, height):
    # Height is an integer primary key. Equal endpoints alone cannot detect holes.
    return db.execute('SELECT MIN(height), MAX(height), COUNT(*) FROM blocks').fetchone() == (
        0, height, height+1)


def synchronized(db, digest, *, allow_legacy=False):
    # Only separately verified old snapshots may omit the writer marker.
    if allow_legacy and not db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='synchronized_tip'").fetchone():
        return True
    return db.execute('SELECT hash FROM synchronized_tip LIMIT 2').fetchall() == [(digest,)]


def mark_synchronized(db, digest):
    """Record only the final tip of a complete writer transaction."""
    if not db.in_transaction or db.execute(
            'SELECT hash FROM blocks ORDER BY height DESC LIMIT 1').fetchone() != (digest,):
        raise ValueError('expected an active update at the requested tip')
    db.execute('DELETE FROM synchronized_tip')
    db.execute('INSERT INTO synchronized_tip VALUES(?)', (digest,))


class Index:
    genesis = GENESIS

    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.executescript("""
            PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS blocks(
              height INTEGER PRIMARY KEY, hash TEXT UNIQUE NOT NULL, time INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS txs(
              txid TEXT PRIMARY KEY, height INTEGER NOT NULL REFERENCES blocks ON DELETE CASCADE);
            CREATE TABLE IF NOT EXISTS outputs(
              txid TEXT NOT NULL REFERENCES txs ON DELETE CASCADE, n INTEGER NOT NULL,
              value INTEGER NOT NULL, script TEXT NOT NULL, PRIMARY KEY(txid,n));
            CREATE TABLE IF NOT EXISTS synchronized_tip(hash TEXT PRIMARY KEY);
            CREATE INDEX IF NOT EXISTS by_script ON outputs(script);
            CREATE INDEX IF NOT EXISTS by_block ON txs(height);
        """)
        # A committed manual edit can preserve the block count, tip and foreign keys.
        # Invalidate the marker in the same transaction as any canonical row change.
        self.track(('blocks', 'txs', 'outputs'))

    def track(self, tables):
        with self.db as db:
            db.execute('BEGIN IMMEDIATE')
            for table in tables:
                for op in ('INSERT', 'UPDATE', 'DELETE'):
                    db.execute(f'''CREATE TRIGGER IF NOT EXISTS invalidate_{table}_{op}
                        AFTER {op} ON {table} BEGIN DELETE FROM synchronized_tip; END''')

    def reusable(self, db):
        last = db.execute('SELECT height,hash FROM blocks ORDER BY height DESC LIMIT 1').fetchone()
        return bool(last and synchronized(db, last[1]) and complete_range(db, last[0]))

    def reset(self, db):
        # Clear child rows explicitly. A partial restore can leave dangling references.
        db.execute('DELETE FROM outputs')
        db.execute('DELETE FROM txs')
        db.execute('DELETE FROM blocks')

    def finish_sync(self, db, height, digest):
        if not complete_range(db, height):
            raise RuntimeError('incomplete block range')
        if not synchronized(db, digest):
            mark_synchronized(db, digest)

    def sync(self, node):
        if node.getblockhash(0) != self.genesis:
            raise ValueError('wrong source chain')
        with self.db as db:
            height = node.getblockcount()
            goal = node.getblockhash(height)
            if not db.in_transaction:
                db.execute('BEGIN IMMEDIATE')
            if not self.reusable(db):
                self.reset(db)
            db.execute('DELETE FROM blocks WHERE height>?', (height,))
            for h, digest in db.execute('SELECT height,hash FROM blocks ORDER BY height DESC'):
                if node.getblockhash(h) == digest:
                    break
            else:
                h, digest = -1, None
            db.execute('DELETE FROM blocks WHERE height>?', (h,))
            for i in range(h+1, height+1):
                expected = node.getblockhash(i)
                block = node.getblock(expected, 2)
                if (block.get('previousblockhash') != digest or block['height'] != i
                        or block['hash'] != expected or not block['tx']):
                    raise RuntimeError('disconnected branch')
                digest = block['hash']
                db.execute('INSERT INTO blocks VALUES(?,?,?)', (i, digest, block['time']))
                for position, tx in enumerate(block['tx']):
                    self.add_transaction(db, i, position, tx)
            if digest != goal or node.getbestblockhash() != goal:
                raise RuntimeError('tip changed during synchronization')
            self.finish_sync(db, height, digest)
        return digest

    def add_transaction(self, db, height, position, tx):
        if not tx['vout']:
            raise ValueError('missing outputs')
        db.execute('INSERT INTO txs VALUES(?,?)', (tx['txid'], height))
        db.executemany('INSERT INTO outputs VALUES(?,?,?,?)', [
            (tx['txid'], out['n'], atomic(out['value']), out['scriptPubKey']['hex'])
            for out in tx['vout']])

    def confirmations(self, txid):
        row = self.db.execute('SELECT (SELECT MAX(height) FROM blocks)-height+1 '
                              'FROM txs WHERE txid=?', (txid,)).fetchone()
        return row[0] if row else 0
