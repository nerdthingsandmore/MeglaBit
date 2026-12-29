"""Exercise private explorer sizing, atomic export, bounded streaming and search."""
import hashlib
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from explorer import export
from index import GENESIS, Index, mark_synchronized
from regional import watch


class Reply:
    """Stand in for a static HTTP response, with a real file for the body."""
    status = 200

    def __init__(self, stream, size):
        self.stream = stream
        self.length = str(size)

    def getheader(self, name):
        return self.length if name == 'Content-Length' else None

    def read(self, n):
        assert 0 < n <= watch.PAGE_CHUNK
        return self.stream.read(n)


def token(kind, n):
    return hashlib.sha256((kind + str(n)).encode()).hexdigest()


def check(browser, density):
    with tempfile.TemporaryDirectory() as folder:
        db = Path(folder)/'synthetic.sqlite'
        dest = Path(folder)/'synthetic.html'
        idx = Index(db)
        with idx.db:
            for h in range(1001):
                digest = GENESIS if h == 0 else token('b', h)
                idx.db.execute('INSERT INTO blocks VALUES(?,?,?)', (h, digest, h))
                for i in range(density):
                    tx = token('t', h*density+i)
                    script = token('s', h*density+i)[:50]
                    idx.db.execute('INSERT INTO txs VALUES(?,?)', (tx, h))
                    idx.db.execute('INSERT INTO outputs VALUES(?,?,?,?)', (tx, 0, 100000001, script))
            mark_synchronized(idx.db, digest)
        started = time.monotonic()
        export(db, dest)
        elapsed = time.monotonic() - started
        size = dest.stat().st_size
        with dest.open('rb') as snapshot, dest.open('rb') as served:
            result = watch.check_snapshot(Reply(served, size), snapshot, size)
            assert result == dict(height=1000, tip=token('b', 1000))
        previous = hashlib.sha256(dest.read_bytes()).digest()
        with idx.db:
            idx.db.execute('INSERT INTO blocks VALUES(?,?,?)', (1001, token('b', 1001), 1001))
        try:
            export(db, dest)
        except ValueError as exc:
            assert 'small local' in str(exc)
        else:
            raise RuntimeError('Height limit not enforced')
        assert hashlib.sha256(dest.read_bytes()).digest() == previous
        idx.db.close()
        print('PASS streaming and height guard, synthetic rows', density*1001,
              'database', db.stat().st_size, 'page', size, 'render seconds', round(elapsed, 3),
              flush=True)
        for width in (360, 1366):
            page = browser.new_page(offline=True, viewport={'width': width, 'height': 900})
            page.goto(dest.as_uri(), timeout=60000)
            measurements = []
            for query in ['1000', token('t', 500*density), token('s', 501*density)[:50],
                          token('b', 502), 'missing']:
                response = page.evaluate("""q => {
                    const input = document.querySelector('input');
                    input.value = q;
                    const start = performance.now();
                    input.dispatchEvent(new Event('input'));
                    return [performance.now()-start, document.querySelector('output').textContent,
                            document.documentElement.scrollWidth <= innerWidth];
                }""", query)
                assert response[1] == ('0 matching blocks' if query == 'missing' else '1 matching blocks')
                assert response[2]
                measurements.append(round(response[0], 1))
            print('PASS', width, 'search handler ms', measurements, flush=True)
            page.close()


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for density in (1, 10, 50):
            check(browser, density)
        browser.close()
