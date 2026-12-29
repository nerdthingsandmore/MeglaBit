"""Exercise the local exporter against a disposable copy of a populated index."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import sys
import tempfile
from threading import Event
from unittest.mock import patch

from explorer import export, publish
from index import mark_synchronized


def run(source, root):
    db = root/'copy.sqlite'
    page = root/'snapshot.html'
    with sqlite3.connect(source.resolve().as_uri()+'?mode=ro', uri=True) as src:
        with sqlite3.connect(db) as dst:
            src.backup(dst)
    src.close()
    dst.close()
    export(db, page)
    first = page.read_bytes()
    assert first.endswith(b'</html>')
    for op in ('fsync', 'replace'):
        with patch('explorer.os.'+op, side_effect=OSError('injected')):
            try:
                publish(page, 'incomplete')
            except OSError as exc:
                assert str(exc) == 'injected'
            else:
                raise AssertionError(op)
        assert page.read_bytes() == first and not list(root.glob('.snapshot-*'))
        print(op, 'failure preserved snapshot')
    for dest in (db, root/'link'):
        if dest != db:
            dest.symlink_to(db)
        try:
            export(db, dest)
        except ValueError as exc:
            assert str(exc) == 'unsafe snapshot destination'
        else:
            raise AssertionError(dest)
    with sqlite3.connect(db) as conn:
        conn.execute('PRAGMA foreign_keys=ON')
        height, = conn.execute('SELECT MAX(height) FROM blocks').fetchone()
        assert height >= 3
        conn.execute('DELETE FROM blocks WHERE height=?', (height,))
        previous, = conn.execute('SELECT hash FROM blocks WHERE height=?', (height-1,)).fetchone()
        mark_synchronized(conn, previous)
    export(db, page)
    second = page.read_bytes()
    assert second != first
    with conn:
        conn.execute('UPDATE outputs SET value=value+1 WHERE rowid=(SELECT MIN(rowid) FROM outputs)')
    try:
        export(db, page)
    except ValueError as exc:
        assert str(exc) == 'index needs synchronization'
    else:
        raise AssertionError('unexpected output edit accepted')
    assert page.read_bytes() == second
    print('PASS unsynchronized edit withheld, last complete page retained')
    with conn:
        conn.execute('DELETE FROM blocks WHERE height=1')
    conn.close()
    try:
        export(db, page)
    except ValueError as exc:
        assert str(exc) == 'incomplete block range'
    else:
        raise AssertionError('gap accepted')
    assert page.read_bytes() == second
    print('unsafe destinations and incomplete chain rejected')
    stop = Event()
    ready = Event()

    def read():
        seen = set()
        count = 0
        while not stop.is_set():
            data = page.read_bytes()
            assert data in (first, second)
            seen.add(data)
            count += 1
            ready.set()
        return count, len(seen)

    with ThreadPoolExecutor(max_workers=1) as pool:
        reader = pool.submit(read)
        try:
            assert ready.wait(5)
            for _ in range(50):
                for version in (first, second):
                    publish(page, version.decode())
        finally:
            stop.set()
        count, versions = reader.result()
        assert versions == 2
        print('PASS', count, 'complete reads during 100 replacements')


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(sys.argv[1]), Path(tmp))
