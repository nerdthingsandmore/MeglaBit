"""Restore a pinned small regtest index in temporary storage inside a private unit."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time

from cryptography.fernet import Fernet, InvalidToken

# Sibling modules are installed by the operator, never extracted from a backup.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from explorer import export
from index import GENESIS

MAX_TOKEN = 1024 * 1024
TX = '80658dfeab42b4f849fadf4eb664ce488ef01256dfaf3098f29c43c8d201de63'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def open_pinned(cipher, token, pin):
    if not 0 < len(token) <= MAX_TOKEN:
        raise ValueError('Unexpected archive size')
    payload = cipher.decrypt(token)
    if digest(payload) != pin:
        raise ValueError('Snapshot differs from the trusted backup')
    return payload


def negative_tests(cipher, token, pin):
    for key, data, expected in ((Fernet(Fernet.generate_key()), token, pin),
                                 (cipher, token[:len(token)//2], pin),
                                 (cipher, token, '0'*64)):
        try:
            open_pinned(key, data, expected)
        except (InvalidToken, ValueError):
            continue
        raise AssertionError('Rejected archive test failed')


def restore(pin, page_pin, tip):
    os.umask(0o077)
    cipher = Fernet((Path(os.environ['CREDENTIALS_DIRECTORY'])/'key').read_bytes())
    token = sys.stdin.buffer.read(MAX_TOKEN+1)
    started = time.monotonic()
    data = open_pinned(cipher, token, pin)
    with tempfile.TemporaryDirectory() as folder:
        db = Path(folder)/'recovery.sqlite'
        db.write_bytes(data)
        with closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True)) as conn:
            conn.execute('PRAGMA trusted_schema=OFF')
            assert conn.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
            assert not conn.execute('PRAGMA foreign_key_check').fetchall()
            assert conn.execute('SELECT hash FROM blocks WHERE height=0').fetchone() == (GENESIS,)
            height, block = conn.execute('SELECT height,hash FROM blocks ORDER BY height DESC LIMIT 1').fetchone()
            assert block == tip and 107 <= height <= 1000
            assert conn.execute('SELECT height FROM txs WHERE txid=?', (TX,)).fetchone() == (102,)
            assert conn.execute('SELECT value FROM outputs WHERE txid=? AND n=0', (TX,)).fetchone() == (100000001,)
            counts = {table: conn.execute('SELECT COUNT(*) FROM '+table).fetchone()[0]
                      for table in ('blocks', 'txs', 'outputs')}
            assert counts['blocks'] == height+1
        page = Path(folder)/'index.html'
        export(db, page)
        assert digest(page.read_bytes()) == page_pin
        elapsed = time.monotonic()-started
    assert not db.exists() and not page.exists()
    negative_tests(cipher, token, pin)
    print(json.dumps(dict(height=height, tip=block, counts=counts, database=pin, html=page_pin,
                          archive=digest(token), recovery_seconds=round(elapsed, 5),
                          cleanup=True, rejection_cases=3), sort_keys=True))


if __name__ == '__main__':
    if not __debug__ or len(sys.argv) != 4:
        sys.exit('Use offsite.py DB_SHA256 HTML_SHA256 TIP with assertions enabled')
    restore(*sys.argv[1:])
