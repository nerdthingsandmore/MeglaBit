"""Back up or independently restore a private, small MeglaBit explorer index."""
import base64
from contextlib import closing
from decimal import Decimal
import hashlib
import http.client
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time

# Import only the deployed exporter and index. No path inside the backup is executable.
sys.path.append('/opt/meglabit/explorer')
from explorer import export
from index import Index, GENESIS

PAYMENT = '80658dfeab42b4f849fadf4eb664ce488ef01256dfaf3098f29c43c8d201de63'
BLOCK = '34d66ca5be3fe730b92040c2220d30cb188a21676423e7db075e3f5f73baaabf'
MAX_BYTES = 64 * 1024 * 1024


def check(db):
    db.execute("PRAGMA trusted_schema=OFF")
    assert db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
    assert not db.execute('PRAGMA foreign_key_check').fetchall()
    assert db.execute('SELECT hash FROM blocks WHERE height=0').fetchone() == (GENESIS,)
    assert db.execute('SELECT hash FROM blocks WHERE height=102').fetchone() == (BLOCK,)
    assert db.execute('SELECT height FROM txs WHERE txid=?', (PAYMENT,)).fetchone() == (102,)
    assert db.execute('SELECT value FROM outputs WHERE txid=? AND n=0', (PAYMENT,)).fetchone() == (100000001,)
    height, tip = db.execute('SELECT height,hash FROM blocks ORDER BY height DESC LIMIT 1').fetchone()
    assert 107 <= height <= 1000
    return height, tip


def backup():
    with closing(sqlite3.connect('file:/var/lib/megb-render/snapshot.sqlite?mode=ro', uri=True)) as source, \
         closing(sqlite3.connect(':memory:')) as copy:
        source.backup(copy)
        check(copy)
        data = copy.serialize()
        assert 0 < len(data) <= MAX_BYTES
    # The operator redirects the binary output into a new private file.
    if sys.stdout.isatty():
        raise RuntimeError('Redirect backup into a private file')
    sys.stdout.buffer.write(data)


class Reader:
    def __init__(self, cookie):
        self.auth = 'Basic ' + base64.b64encode(cookie.strip()).decode()

    def __getattr__(self, method):
        if method not in ('getblockhash', 'getblockcount', 'getbestblockhash', 'getblock'):
            raise AttributeError(method)

        def rpc(*params):
            c = http.client.HTTPConnection('127.0.0.1', 29543, timeout=5)
            try:
                c.request('POST', '/', json.dumps(dict(id=1, method=method, params=params)),
                          {'Authorization': self.auth, 'Content-Type': 'application/json'})
                res = c.getresponse()
                assert res.status == 200
                data = json.loads(res.read(), parse_float=Decimal)
                assert data['error'] is None
                return data['result']
            finally:
                c.close()
        return rpc


def verify(data, expected):
    if not 0 < len(data) <= MAX_BYTES or hashlib.sha256(data).hexdigest() != expected:
        raise ValueError('Backup digest mismatch')


def run(root, expected):
    creds = Path(os.environ['CREDENTIALS_DIRECTORY'])
    reader = Reader((creds/'reader').read_bytes())
    started = time.monotonic()
    data = (creds/'snapshot').read_bytes()
    verify(data, expected)
    path = root/'restored.sqlite'
    path.write_bytes(data)
    with closing(sqlite3.connect(path)) as restored:
        saved_height, _ = check(restored)
    idx = Index(path)
    with closing(idx.db):
        tip = idx.sync(reader)
        height, digest = check(idx.db)
        assert digest == tip
        assert idx.confirmations(PAYMENT) == height - 101
        payment = next(tx for tx in reader.getblock(BLOCK, 2)['tx'] if tx['txid'] == PAYMENT)
        script = payment['vout'][0]['scriptPubKey']['hex']
        assert (PAYMENT, 0, 100000001) in idx.db.execute(
            'SELECT txid,n,value FROM outputs WHERE script=?', (script,)).fetchall()
    dest = root/'restored.html'
    export(path, dest)
    html = dest.read_bytes()
    assert all(s.encode() in html for s in (PAYMENT, BLOCK, script, tip))
    recovered = time.monotonic()
    print('PASS restore and render', saved_height, 'to', height, tip,
          'seconds', round(recovered-started, 4))
    # Compare every indexed row to a fresh replay from the wallet-free backing node.
    fresh = root/'replay.sqlite'
    rebuild = Index(fresh)
    with closing(rebuild.db):
        assert rebuild.sync(reader) == tip
        assert check(rebuild.db) == (height, tip)
        rebuild.db.execute('ATTACH DATABASE ? AS restored', (str(path),))
        for table, order in [('blocks','height'), ('txs','txid'), ('outputs','txid,n')]:
            rows = [rebuild.db.execute(f'SELECT * FROM {name}.{table} ORDER BY {order}').fetchall()
                    for name in ('main','restored')]
            assert rows[0] == rows[1]
            print('PASS matching', table, len(rows[0]))
    export(fresh, root/'replay.html')
    assert (root/'replay.html').read_bytes() == html
    print('PASS independent rebuild and compare, seconds', round(time.monotonic()-recovered, 4))
    try:
        verify(bytes([data[0] ^ 1])+data[1:], expected)
    except ValueError:
        print('PASS damaged backup rejected')
    else:
        raise AssertionError('accepted corrupted copy')
    # Inject one noncanonical block and output into the disposable restore only.
    idx = Index(path)
    with closing(idx.db):
        with idx.db:
            idx.db.execute('DELETE FROM blocks WHERE height=?', (height,))
            idx.db.execute('INSERT INTO blocks VALUES(?,?,0)', (height, 'f'*64))
            idx.db.execute('INSERT INTO txs VALUES(?,?)', ('e'*64, height))
            idx.db.execute('INSERT INTO outputs VALUES(?,0,1,?)', ('e'*64, '51'))
        assert idx.sync(reader) == tip
        assert not idx.db.execute('SELECT 1 FROM outputs WHERE txid=?', ('e'*64,)).fetchone()
        assert check(idx.db) == (height, tip)
    export(path, dest)
    assert dest.read_bytes() == html
    assert reader.getbestblockhash() == tip
    print('PASS stale branch replaced and original page recovered')


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    os.umask(0o077)
    if sys.argv[1:] == ['backup']:
        backup()
    elif len(sys.argv) == 3 and sys.argv[1] == 'check':
        with tempfile.TemporaryDirectory() as tmp:
            run(Path(tmp), sys.argv[2])
    else:
        raise SystemExit('Use backup or check SHA256')
