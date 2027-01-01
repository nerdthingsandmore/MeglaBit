"""Private read-only explorer transport and self-contained historical snapshot exporter."""
from base64 import b64encode
from contextlib import closing
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import sqlite3
import sys
from threading import Lock
import time

from history import GENESIS, MAINNET, REGTEST, Observation, _read_at, address_for, cashaddr, read

VIEW = Path(__file__).with_name('view')
PAGE = 10


def json_bytes(value):
    return json.dumps(value, separators=(',', ':'), ensure_ascii=True, allow_nan=False).encode()


def markup(data=None, *, network=REGTEST):
    if network not in (REGTEST, MAINNET) or (network == MAINNET and data is not None):
        raise ValueError('Unsupported explorer view')
    mainnet = network == MAINNET
    name = 'MeglaBit mainnet' if mainnet else 'Private regtest'
    context = dict(prefix=network.prefix, name=name,
                   label='Mainnet' if mainnet else 'Test funds only', mainnet=mainnet)
    css = (VIEW/'screen.css').read_text()
    js = (VIEW/'app.js').read_text()
    script = ('const ARCHIVE=' + json_bytes(data).decode().replace('<', r'\u003c') + ';\n'
              + 'const NETWORK=' + json_bytes(context).decode() + ';\n' + js)
    picture = 'data:image/webp;base64,' + b64encode((VIEW/'coin.webp').read_bytes()).decode()

    def pin(text):
        return "'sha256-" + b64encode(sha256(text.encode()).digest()).decode() + "'"

    connect = "'none'" if data is not None else "'self'"
    policy = (f"default-src 'none'; img-src data:; script-src {pin(script)}; style-src {pin(css)}; "
              f"connect-src {connect}; form-action 'none'; base-uri 'none'; object-src 'none'")
    raw = (VIEW/'screen.html').read_text()
    for tag, value in (('POLICY', policy), ('CSS', css), ('COIN', picture), ('SCRIPT', script),
                       ('NETWORK_NAME', name), ('NETWORK_LABEL', context['label'])):
        assert raw.count('%%'+tag+'%%') == 1
        raw = raw.replace('%%'+tag+'%%', value)
    return raw.encode(), policy


def archive(folder):
    """Export a frozen, wallet-free test index. Never convert its timestamp to live status."""
    meta = json.loads((folder/'sample.json').read_text())
    path = folder/'history.sqlite'
    obs = Observation(meta['genesis'], meta['height'], meta['tip'], meta['observed'], frozenset())
    if obs.genesis != GENESIS or not 0 <= obs.height <= 1000:
        raise ValueError('Requires a bounded MeglaBit regtest snapshot')
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True)) as db:
        db.execute('BEGIN')
        if db.execute('PRAGMA journal_mode').fetchone() != ('delete',):
            raise ValueError('Use a closed single-file history snapshot')
        count, = db.execute('SELECT COUNT(*) FROM blocks').fetchone()
        if count != obs.height+1:
            raise ValueError('Incomplete block history')
        check = sha256()
        with path.open('rb') as f:
            for part in iter(lambda: f.read(65536), b''):
                check.update(part)
        if check.hexdigest() != meta.get('history_sha256'):
            raise ValueError('History changed after source verification')
        if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)] or db.execute(
                'PRAGMA foreign_key_check').fetchall():
            raise ValueError('Invalid history database')
        if db.execute('SELECT COUNT(*) FROM txs').fetchone()[0] > 3000:
            raise ValueError('Use paginated views for a larger history')
        result = {}

        def collect(route):
            offset = 0
            while True:
                suffix = f'?limit={PAGE}&offset={offset}' if route != '/v1/tip' else ''
                code, body = _read_at(path, obs, route+suffix, 'GET', obs.observed, snapshot=db)
                if code != 200:
                    raise ValueError('Unverified snapshot page')
                result[route+'@'+str(offset)] = body
                if route == '/v1/tip':
                    return
                if 'inputs' in body:
                    more = body['inputs']['next_offset'] or body['outputs']['next_offset']
                else:
                    more = body['next_offset']
                if more is None:
                    return
                if more != offset + PAGE:
                    raise ValueError('Unexpected page position')
                offset = more

        for route in ('/v1/tip', '/v1/blocks', '/v1/transactions'):
            collect(route)
        for height, in db.execute('SELECT height FROM blocks'):
            collect('/v1/blocks/'+str(height))
        aliases = {block: str(h) for h, block in db.execute('SELECT height,hash FROM blocks')}
        for txid, in db.execute('SELECT txid FROM txs'):
            collect('/v1/transactions/'+txid)
        for script, in db.execute('SELECT DISTINCT script FROM outputs'):
            addr = address_for(script)
            if addr:
                collect('/v1/addresses/'+addr)
                prefix, kind, payload = cashaddr.decode(addr)
                aliases[cashaddr.encode_full(prefix, kind+2, payload)] = addr
    return dict(pages=result, aliases=aliases)


class Quota:
    """Single client budget for the loopback-only test server."""
    def __init__(self, burst=90, rate=12):
        self.burst, self.rate = burst, rate
        self.left, self.last = burst, time.monotonic()
        self.lock = Lock()

    def allow(self):
        with self.lock:
            now = time.monotonic()
            self.left = min(self.burst, self.left+(now-self.last)*self.rate)
            self.last = now
            if self.left < 1:
                return False
            self.left -= 1
            return True


class Portal(HTTPServer):
    """Transient integration fixture. Bind exclusively to the IPv4 loopback interface."""
    def __init__(self, path, observe, quota=None, *, port=0, network=REGTEST):
        self.path = path
        self.observe = observe
        self.network = network
        self.quota = quota or Quota()
        self.body, self.policy = markup(network=network)
        super().__init__(('127.0.0.1', port), Handler)


class Handler(BaseHTTPRequestHandler):
    timeout = 3
    server_version = 'MeglaBit'
    sys_version = ''

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.headers.get_all('Host') != ['127.0.0.1:'+str(self.server.server_port)]:
            return self.output(400, dict(error='invalid host'))
        if 'Transfer-Encoding' in self.headers or self.headers.get_all('Content-Length') not in (None, ['0']):
            return self.output(400, dict(error='body not accepted'))
        if not self.server.quota.allow():
            return self.output(429, dict(error='retry later'))
        if self.command != 'GET':
            return self.output(405, dict(error='read only'))
        if self.path == '/':
            return self.output(200, self.server.body, html=True)
        if self.path == '/healthz':
            return self.output(200, dict(healthy=True))
        try:
            state = self.server.observe()
        except (OSError, ValueError, RuntimeError):
            state = None
        return self.output(*read(self.server.path, state, self.path, network=self.server.network))

    do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = do_GET

    def output(self, status, data, html=False):
        payload = data if html else json_bytes(data)
        if len(payload) > 1024*1024:
            payload, status, html = b'{"error":"response too large"}', 503, False
        self.send_response(status)
        self.send_header('Content-Security-Policy', self.server.policy+"; frame-ancestors 'none'")
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Type', 'text/html; charset=utf-8' if html else 'application/json')
        self.send_header('Content-Length', str(len(payload)))
        if status == 405:
            self.send_header('Allow', 'GET')
        if status == 429:
            self.send_header('Retry-After', '1')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(payload)


if __name__ == '__main__':
    if len(sys.argv) != 3 or not __debug__:
        sys.exit('Usage: python3 -B portal.py snapshot-directory new-file.html')
    payload, _ = markup(archive(Path(sys.argv[1])))
    with Path(sys.argv[2]).open('xb') as out:
        out.write(payload)
    print('PASS standalone snapshot', len(payload), 'bytes')
