"""Measure local explorer reads on an isolated synthetic index with no upstream RPC."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from hashlib import sha256
from http.client import HTTPConnection
import json
import math
import os
from pathlib import Path
import socket
import sys
import tempfile
from threading import Barrier, Thread
import time
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
from index import mark_synchronized
from history import GENESIS, REGTEST, History, Observation, address_for
from portal import Portal


WORKERS = 4
BATCHES = 32
AMOUNT = 2_500_000_000
DEST = '76a914' + '11'*20 + '88ac'


def key(kind, height, position=0):
    return sha256(f"{kind}-{height}-{position}".encode('ascii')).hexdigest()


def fixture(path, *, replaced=False, network=REGTEST):
    """Populate read tables directly. Synthetic rows exercise queries, not block validation."""
    with closing(History(path, network=network).db) as db, db:
        for h in range(1001):
            digest = key('block', h) if h else network.genesis
            if replaced and h == 1000:
                digest = key('alternate', h)
            db.execute('INSERT INTO blocks VALUES(?,?,?)', (h, digest, 1_600_000_000+h*300))
            for pos in range(56 if h > 100 else 1):
                new_payment = replaced and h == 1000 and pos == 55
                tx = key('alternate-tx' if new_payment else 'tx', h, pos)
                db.execute('INSERT INTO txs VALUES(?,?)', (tx, h))
                db.execute('INSERT INTO positions VALUES(?,?)', (tx, pos))
                script = DEST if pos == 55 and not new_payment else '76a914'+key('script', h, pos)[:40]+'88ac'
                db.execute('INSERT INTO outputs VALUES(?,?,?,?)',
                           (tx, 0, AMOUNT-pos*100 if h else 0, script if h else '6a'))
                if pos:
                    prev = key('tx', h-100) if pos == 1 else key('tx', h, pos-1)
                    db.execute('INSERT INTO spends VALUES(?,?,?,?)', (tx, 0, prev, 0))
        assert db.execute('PRAGMA foreign_key_check').fetchone() is None
        assert db.execute('PRAGMA integrity_check').fetchone() == ('ok',)
        assert db.execute('SELECT COUNT(*) FROM txs').fetchone() == (50501,)
        mark_synchronized(db, digest)


def request(port, path, expected=200):
    with closing(HTTPConnection('127.0.0.1', port, timeout=6)) as conn:
        conn.request('GET', path)
        response = conn.getresponse()
        assert response.status == expected, (path, response.status)
        assert response.getheader('Cache-Control') == 'no-store'
        assert response.getheader('Content-Type') == 'application/json'
        if expected == 429:
            assert response.getheader('Retry-After') == '1'
        return json.loads(response.read())


def cases(network=REGTEST):
    block, tx = key('block', 1000), key('tx', 1000, 55)
    activity = '/v1/addresses/' + quote(address_for(DEST, network), safe='')
    return [
        ('/v1/tip', lambda d: d['ready'] and d['hash'] == d['indexed_hash'] == block),
        ('/v1/blocks', lambda d: d['items'][0]['hash'] == block and len(d['items']) == 20),
        ('/v1/blocks/1000', lambda d: d['hash'] == block and d['confirmations'] == 1),
        ('/v1/blocks/'+block+'?offset=50', lambda d: d['items'][-1] == tx and len(d['items']) == 6),
        ('/v1/transactions', lambda d: d['items'][0]['txid'] == tx and len(d['items']) == 20),
        ('/v1/transactions/'+tx, lambda d: d['block'] == block and d['fee_atomic'] == '100'),
        (activity, lambda d: d['balance_atomic'] == str(900*(AMOUNT-5500)) and d['items'][0]['txid'] == tx),
        (activity+'?offset=880&tip='+block, lambda d: d['items'][-1]['height'] == 101 and d['next_offset'] is None),
    ]


@contextmanager
def serving(path, observe, *, port=0, network=REGTEST):
    with Portal(path, observe, port=port, network=network) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(5)
            assert not thread.is_alive()


def workload(fetch, set_fresh, server, network=REGTEST):
    """Identical HTTP and HTTPS clients, request order, rate and assertions."""
    routes = cases(network)
    gate = Barrier(WORKERS, timeout=10)

    def measure(i):
        route, check = routes[i % len(routes)]
        gate.wait()
        start = time.monotonic()
        data = fetch(route)
        latency = time.monotonic()-start
        assert check(data), route
        return latency

    latencies = []
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        started = time.monotonic()
        for batch in range(BATCHES):
            tick = time.monotonic()
            latencies.extend(pool.map(measure, range(batch*WORKERS, (batch+1)*WORKERS)))
            time.sleep(max(0, tick+.5-time.monotonic()))
        elapsed = time.monotonic()-started
        set_fresh(False)
        requests = [pool.submit(fetch, route, 503) for route, _ in routes]
        for future in requests:
            data = future.result()
            assert 'items' not in data and 'balance_atomic' not in data and 'outputs' not in data
        set_fresh(True)
        assert routes[6][1](fetch(routes[6][0]))
    original = server.quota
    server.quota = type(server.quota)(burst=2, rate=0)
    try:
        for status in (200, 200, 429):
            fetch('/healthz', status)
    finally:
        server.quota = original
    latencies.sort()
    return dict(queries=len(latencies), clients=WORKERS, routes=len(routes), elapsed_seconds=round(elapsed, 3),
                p95_ms=round(latencies[math.ceil(.95*len(latencies))-1]*1000, 2),
                worst_ms=round(latencies[-1]*1000, 2), stale_rejections=len(routes),
                recovery=True, quota_checked=True)


def trial(path):
    fresh = True

    def update(value):
        nonlocal fresh
        fresh = value

    def observe():
        return Observation(GENESIS, 1000, key('block', 1000), int(time.time())-(0 if fresh else 300), frozenset())

    with serving(path, observe) as server:
        def fetch(route, expected=200):
            return request(server.server_port, route, expected)
        return workload(fetch, update, server)


def main():
    if not __debug__ or os.geteuid() == 0 or socket.if_nameindex() != [(1,'lo')]:
        sys.exit("Require assertions and an unprivileged, isolated loopback namespace")
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch)/'load.sqlite'
        fixture(path)
        before = sha256(path.read_bytes()).digest()
        result = trial(path)
        assert sha256(path.read_bytes()).digest() == before
        result.update(blocks=1001, transactions=50501, index_bytes=path.stat().st_size,
                      data_unchanged=True, synthetic=True)
        print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
