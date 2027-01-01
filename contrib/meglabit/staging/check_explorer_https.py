"""Exercise an ephemeral private explorer through a real loopback TLS reverse proxy."""
from contextlib import ExitStack, closing, contextmanager
from hashlib import file_digest
from http.client import HTTPSConnection
import json
import os
from pathlib import Path
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_portal_load import AMOUNT, DEST, cases, fixture, key, serving, workload
from index import mark_synchronized
from history import REGTEST, Observation, address_for, cashaddr, read

HOST = '127.0.0.1'
OLD = key('block', 1000)
NEW = key('alternate', 1000)
PAID = key('tx', 1000, 55)
MOVED = key('alternate-tx', 1000, 55)
ADDRESS = address_for(DEST)
ACTIVITY = '/v1/addresses/'+quote(ADDRESS, safe='')
UNIT = AMOUNT-5500


def isolation():
    if not __debug__ or not os.geteuid() or socket.if_nameindex() != [(1, 'lo')]:
        sys.exit('Use an unprivileged account with assertions in a private loopback namespace')
    group = Path('/sys/fs/cgroup')/Path('/proc/self/cgroup').read_text().strip().split('::')[-1].lstrip('/')
    budget = group.parent
    if (budget.name != 'megbexplorer.slice' or (budget/'cpu.max').read_text().strip() != '50000 100000'
            or int((budget/'memory.max').read_text()) != 2**30):
        sys.exit('Use the existing capped private explorer slice')
    return group


def certificates(folder):
    """Make a temporary issuer and one IP-specific server certificate for this trial."""
    def openssl(*args):
        subprocess.run(['/usr/bin/openssl', *args], cwd=folder, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=10)

    opts = ['-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:prime256v1', '-nodes']
    openssl('req', '-x509', *opts, '-subj', '/CN=Private explorer trial', '-days', '1',
            '-addext', 'basicConstraints=critical,CA:TRUE', '-addext', 'keyUsage=critical,keyCertSign',
            '-keyout', 'issuer.key', '-out', 'issuer.pem')
    openssl('req', '-new', *opts, '-subj', '/CN=Local explorer', '-keyout', 'leaf.key', '-out', 'leaf.csr')
    (folder/'extensions').write_text('subjectAltName=IP:127.0.0.1\nbasicConstraints=critical,CA:FALSE\n'
                                     'keyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n')
    openssl('x509', '-req', '-in', 'leaf.csr', '-CA', 'issuer.pem', '-CAkey', 'issuer.key',
            '-CAcreateserial', '-days', '1', '-extfile', 'extensions', '-out', 'leaf.pem')
    (folder/'issuer.key').unlink()
    return ssl.create_default_context(cafile=folder/'issuer.pem')


class Client:
    def __init__(self, port, tls):
        self.port = port
        self.tls = tls
        self.url = f'https://{HOST}:{port}/'

    def fetch(self, path, expected=200, method='GET', body=None, headers=None):
        with closing(HTTPSConnection(HOST, self.port, timeout=10, context=self.tls)) as conn:
            conn.request(method, path, body=body, headers=headers or {})
            reply = conn.getresponse()
            assert reply.status == expected, (method, path.split('/')[1], reply.status, expected)
            for header, value in (('Cache-Control','no-store'), ('Referrer-Policy','no-referrer'),
                                  ('X-Content-Type-Options','nosniff'), ('X-Frame-Options','DENY')):
                assert reply.getheader(header) == value, (header, reply.getheader(header))
            if expected == 405:
                assert reply.getheader('Allow') == 'GET'
            if expected == 429:
                assert reply.getheader('Retry-After') == '1'
            payload = reply.read(1024*1024+1)
            assert len(payload) <= 1024*1024
            if path == '/' and expected == 200:
                assert reply.getheader('Content-Type').startswith('text/html')
                assert "frame-ancestors 'none'" in reply.getheader('Content-Security-Policy')
                return payload
            assert reply.getheader('Content-Type') == 'application/json'
            return json.loads(payload)


@contextmanager
def proxy(folder, backend):
    tls = certificates(folder)
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        front = sock.getsockname()[1]
    template = (HERE/'explorer-trial.conf').read_text()
    (folder/'trial.conf').write_text(template.replace('FRONT_PORT', str(front)).replace('BACK_PORT', str(backend)))
    args = ['/usr/sbin/nginx','-p',str(folder)+'/', '-c','trial.conf', '-e','stderr']
    subprocess.run(args+['-t'], check=True, timeout=10, stdout=subprocess.DEVNULL)
    with subprocess.Popen(args) as process:
        try:
            client = Client(front, tls)
            for _ in range(100):
                try:
                    assert client.fetch('/healthz') == {'healthy':True}
                    break
                except ConnectionRefusedError:
                    assert process.poll() is None
                    time.sleep(.05)
            else:
                raise RuntimeError('Trial proxy not ready')
            (folder/'leaf.key').unlink()
            with closing(HTTPSConnection(HOST, front, timeout=5)) as conn:
                try:
                    conn.connect()
                except ssl.SSLCertVerificationError:
                    pass
                else:
                    raise AssertionError('Trial certificate unexpectedly trusted without test issuer')
            yield client
        finally:
            process.terminate()
            try:
                process.wait(5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                raise


class Source:
    """Change only the trusted observation seen by the disposable read adapter."""
    def __init__(self, network=REGTEST):
        self.tip = OLD
        self.fresh = True
        self.network = network

    def observe(self):
        return Observation(self.network.genesis, 1000, self.tip, int(time.time()) if self.fresh else 0, frozenset())

    def update(self, fresh):
        self.fresh = fresh


def controls(client):
    fetch = client.fetch
    assert b'Private regtest' in fetch('/')
    assert fetch('/readyz')['ready']
    for method in ('POST','PUT','PATCH','DELETE','OPTIONS'):
        assert fetch('/v1/tip',405,method=method) == dict(error='read only')
    fetch('/v1/tip',400,body=b'x')
    fetch('/v1/tip',400,headers={'Host':'other.invalid'})
    fetch('/v1/blocks?limit=51',400)
    fetch('/v1/transactions/'+'0'*64,404)
    fetch(ACTIVITY.replace('%3A','%253A'),400)
    _, kind, payload = cashaddr.decode(ADDRESS)
    for prefix in ('meglabittest','meglabit'):
        foreign = cashaddr.encode_full(prefix,kind,payload)
        fetch('/v1/addresses/'+quote(foreign,safe=''),400)
    fetch('/history.sqlite',404)
    fetch('/v1/addresses/'+('x'*520),414)
    assert fetch('/healthz') == {'healthy':True}


def replacement(path, source, fetch):
    """Replace the final transfer and block hash together at the same height."""
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('BEGIN IMMEDIATE')
        db.execute('DELETE FROM txs WHERE txid=?', (PAID,))
        db.execute('UPDATE blocks SET hash=? WHERE height=1000', (NEW,))
        db.execute('INSERT INTO txs VALUES(?,1000)', (MOVED,))
        db.execute('INSERT INTO positions VALUES(?,55)', (MOVED,))
        db.execute('INSERT INTO outputs VALUES(?,0,?,?)',
                   (MOVED, UNIT, '76a914'+key('script',1000,55)[:40]+'88ac'))
        db.execute('INSERT INTO spends VALUES(?,0,?,0)', (MOVED,key('tx',1000,54)))
        # Readers can only see the last commit. Stop showing figures as soon as the node moves.
        for route, check in cases(source.network):
            assert check(fetch(route)), route
        source.tip = NEW
        for route,_ in cases(source.network):
            result = fetch(route,503)
            assert not {'balance_atomic','items','inputs','outputs'} & result.keys()
        assert fetch('/readyz',503)['ready'] is False
        assert db.execute('PRAGMA foreign_key_check').fetchone() is None
        mark_synchronized(db, NEW)
    assert fetch('/v1/tip')['indexed_hash'] == NEW
    assert fetch('/v1/transactions/'+PAID)['status'] == 'orphaned'
    assert fetch('/v1/transactions/'+MOVED)['status'] == 'confirmed'
    activity = '/v1/addresses/'+quote(address_for(DEST, source.network),safe='')
    assert fetch(activity)['balance_atomic'] == str(899*UNIT)
    for route in ('/v1/blocks','/v1/transactions','/v1/blocks/1000',activity):
        assert fetch(route+'?limit=10&offset=10&tip='+OLD,409) == {'error':'chain changed'}
    fetch('/v1/blocks/'+OLD,404)


def fingerprint(path):
    with path.open('rb') as stream:
        return file_digest(stream,'sha256').hexdigest()


def compare(db, fresh, source, fetch):
    activity = '/v1/addresses/'+quote(address_for(DEST, source.network),safe='')
    routes=['/v1/blocks','/v1/blocks/'+NEW,'/v1/blocks/1000?offset=50',
            '/v1/transactions','/v1/transactions/'+MOVED,activity, activity+'?offset=880&tip='+NEW]
    for route in routes:
        status, expected = read(fresh,source.observe(),route,network=source.network)
        assert status == 200 and expected == fetch(route)
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute('PRAGMA integrity_check').fetchone() == ('ok',)
        conn.execute('ATTACH DATABASE ? AS candidate',(str(fresh),))
        for table in ('blocks','txs','positions','outputs','spends'):
            a,b = ('SELECT * FROM '+name+'.'+table for name in ('main','candidate'))
            for left,right in [(a,b),(b,a)]:
                assert conn.execute(left+' EXCEPT '+right+' LIMIT 1').fetchone() is None,table
        assert conn.execute('SELECT txid FROM displaced').fetchall() == [(PAID,)]
    return len(routes)


def run(folder, group, browser):
    db, clean = folder/'original.sqlite', folder/'new.sqlite'
    fixture(db)
    start = fingerprint(db)
    source = Source()
    with ExitStack() as backend:
        server = backend.enter_context(serving(db,source.observe))
        port = server.server_port
        with proxy(folder,port) as client:
            controls(client)
            print('PASS verified test certificate, read-only controls, address and paging rules',flush=True)
            results = workload(client.fetch, source.update, server)
            assert fingerprint(db)==start
            print('PASS TLS load, stale reads, quota and unchanged database',flush=True)
            with ExitStack() as view:
                if browser:
                    from check_explorer_browser import explore
                    ui = view.enter_context(explore(client,folder))
                replacement(db,source,client.fetch)
                replaced = fingerprint(db)
                assert replaced != start
                if browser:
                    ui.after_change()
                backend.close()
                for route,_ in cases():
                    assert client.fetch(route,503)==dict(error='explorer unavailable')
                if browser:
                    ui.after_outage()
                restarted = backend.enter_context(serving(db,source.observe,port=port))
                assert restarted.server_port == port
                assert client.fetch('/readyz')['ready']
                assert client.fetch(ACTIVITY)['balance_atomic']==str(899*UNIT)
                if browser:
                    ui.after_restart()
                    results.update(ui.results)
            assert fingerprint(db)==replaced
            print('PASS equal-height replacement, pending writer, stale page and backend restart', flush=True)
            fixture(clean,replaced=True)
            compared = compare(db,clean,source,client.fetch)
            assert fingerprint(db)==replaced
    results.update(blocks=1001,transactions=50501,synthetic=True,private=True,https=True,
                   index_bytes=db.stat().st_size, load_unchanged=True, rejected_untrusted=True,
                   held_during_lag=8, conflicts=4, restart=True, outage_503=8, compared=compared,
                   original_balance=900*UNIT,replacement_balance=899*UNIT,
                   peak_bytes=int((group/'memory.peak').read_text()),
                   cpu_max=(group/'cpu.max').read_text().strip(),
                   memory_max=int((group/'memory.max').read_text()))
    print(json.dumps(results,sort_keys=True), flush=True)


if __name__ == '__main__':
    group = isolation()
    if sys.argv[1:] not in ([],['--browser']):
        sys.exit('Use --browser for the optional Chromium exercise')
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp), group, '--browser' in sys.argv)
