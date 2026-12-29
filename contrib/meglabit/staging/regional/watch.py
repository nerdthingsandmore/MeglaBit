"""Read-only private regtest checks. No public listener or external delivery."""
import base64
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import time

GENESIS = '7a6e4d7e0a7c97071c2ca945dc5a9be1e8f476171eabdd819b2af84ba1636c39'
REGIONS = {'europe': '127.0.0.1:29541', 'singapore': '127.0.0.1:29542'}
UNITS = ('megb-regional.service', 'megb-index.service', 'megb-refresh.timer',
         'megb-eu.socket', 'megb-sg.socket', 'nginx.service', 'megb-roadmap.path')
ROADMAP = Path('/var/lib/megb-roadmap/roadmap.html')
REQUIRED_IDS = Path('/opt/meglabit/roadmap/roadmap.ids')
ROADMAP_LIMIT = 2_000_000
EXPIRY_WARNING = 14 * 86400
GIB = 1024**3
MAX_GAP = 1800
MAX_SILENCE = 300
MAX_PAGE_AGE = 120
PAGE_PATH = Path('/var/cache/megb-page/index.html')
PAGE_LIMIT = 64 * 1024**2
PAGE_CHUNK = 64 * 1024


def request(port, method, payload=None, headers=None, limit=512*1024):
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=3)
    try:
        c.request(method, '/', body=payload, headers=headers or {})
        reply = c.getresponse()
        if reply.status != 200:
            raise ValueError('unexpected HTTP status')
        raw = reply.read(limit+1)
        if len(raw) > limit:
            raise ValueError('response exceeds local limit')
        return raw
    finally:
        c.close()


def rpc(method, *params):
    key = (Path(os.environ['CREDENTIALS_DIRECTORY'])/'observer').read_bytes().strip()
    headers = {'Authorization': 'Basic '+base64.b64encode(key).decode(),
               'Content-Type': 'application/json'}
    data = json.loads(request(29443, 'POST', json.dumps(dict(method=method, params=params, id=1)), headers))
    if data['error'] is not None:
        raise ValueError('read request failed')
    return data['result']


def read_node():
    info = rpc('getblockchaininfo')
    if info['chain'] != 'regtest' or rpc('getblockhash', 0) != GENESIS:
        raise ValueError('wrong network')
    tip = info['bestblockhash']
    head = rpc('getblockheader', tip)
    if head['hash'] != tip or head['height'] != info['blocks']:
        raise ValueError('inconsistent block response')
    return dict(height=head['height'], tip=tip, header_time=head['time'],
                work=info['chainwork'], headers=info['headers'])


def read_links():
    peers = {p['addr']: p for p in rpc('getpeerinfo') if not p['inbound']}
    return {region: dict(connected=peers[address]['conntime'], lastrecv=peers[address]['lastrecv'],
                         common_height=peers[address].get('synced_blocks', -1))
            for region, address in REGIONS.items() if address in peers}


def check_snapshot(reply, snapshot, size):
    """Compare the served bytes with one locally published version, in bounded reads."""
    if (reply.status != 200 or not 0 < size <= PAGE_LIMIT or
            reply.getheader('Content-Length') != str(size) or
            reply.getheader('Transfer-Encoding') is not None):
        raise ValueError('unexpected explorer response')
    deadline = time.monotonic() + 6
    first = last = b''
    while size:
        count = min(size, PAGE_CHUNK)
        data = reply.read(count)
        if time.monotonic() > deadline:
            raise TimeoutError('slow explorer response')
        if len(data) != count or data != snapshot.read(count):
            raise ValueError('inconsistent explorer response')
        first = first or data
        last = (last + data[-64:])[-64:]
        size -= count
    match = re.search(rb'Local regtest snapshot .*?Block (\d+) .*?Test funds only</p>\s*<code>([0-9a-f]{64})</code>', first)
    if not match or not last.rstrip().endswith(b'</html>'):
        raise ValueError('invalid explorer snapshot')
    return dict(height=int(match[1]), tip=match[2].decode())


def read_page():
    # A renderer rename can fall between open() and GET. Retry once on replacement.
    for attempt in range(2):
        with PAGE_PATH.open('rb') as snapshot:
            stat = os.fstat(snapshot.fileno())
            conn = http.client.HTTPConnection('127.0.0.1', 29580, timeout=3)
            try:
                conn.request('GET', '/')
                with conn.getresponse() as reply:
                    page = check_snapshot(reply, snapshot, stat.st_size)
                return dict(page, updated=int(stat.st_mtime))
            except ValueError:
                if attempt or os.path.samestat(stat, PAGE_PATH.stat()):
                    raise
            finally:
                conn.close()


class LocalOrigin(http.client.HTTPSConnection):
    """Verify the public hostname against the local HTTPS server, without DNS."""
    def __init__(self):
        super().__init__('meglabit.org', timeout=3)

    def connect(self):
        raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            raw.settimeout(self.timeout)
            raw.connect(('127.0.0.1', 443))
            self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=self.host)
            self.expires = int(ssl.cert_time_to_seconds(self.sock.getpeercert()['notAfter']))
        except Exception:
            raw.close()
            raise


def roadmap_response(expected):
    origin = LocalOrigin()
    try:
        origin.request('GET', '/roadmap')
        with origin.getresponse() as reply:
            if (reply.status != 200 or reply.getheader('Content-Length') != str(len(expected))
                    or reply.getheader('Transfer-Encoding') is not None
                    or reply.getheader('Content-Type', '').split(';')[0] != 'text/html'
                    or reply.read(len(expected)+1) != expected):
                raise ValueError('inconsistent roadmap response')
        return origin.expires
    finally:
        origin.close()


def read_roadmap():
    unit = subprocess.run(['systemctl', 'show', 'megb-roadmap.service', '-p', 'LoadState',
                           '-p', 'Result', '-p', 'ActiveState'], capture_output=True, timeout=4, text=True)
    fields = dict(line.split('=', 1) for line in unit.stdout.splitlines())
    if unit.returncode or fields.get('LoadState') != 'loaded':
        raise ValueError('publisher state unavailable')
    healthy = fields['Result'] == 'success' and fields['ActiveState'] in ('active', 'activating', 'inactive')
    required = set(REQUIRED_IDS.read_text(encoding='ascii').splitlines())
    for attempt in range(2):
        with os.fdopen(os.open(ROADMAP, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as file:
            info = os.fstat(file.fileno())
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= ROADMAP_LIMIT:
                raise ValueError('invalid roadmap file')
            data = file.read(ROADMAP_LIMIT+1)
        keys = re.findall(r'<li id="step-([a-z][a-z0-9-]*)" data-state="', data.decode('utf-8'))
        if (len(data) != info.st_size or not required or not required.issubset(keys)
                or len(keys) != len(set(keys)) or not data.rstrip().endswith(b'</html>')):
            raise ValueError('incomplete roadmap')
        try:
            expiry = roadmap_response(data)
        except ValueError:
            if attempt or os.path.samestat(info, ROADMAP.stat()):
                raise
            continue
        return dict(steps=len(keys), updated=int(info.st_mtime), expires=expiry, publisher=healthy)


def read_units():
    result = subprocess.run(['systemctl', 'is-active', *UNITS], capture_output=True,
                            timeout=5, text=True)
    values = result.stdout.splitlines()
    if len(values) != len(UNITS):
        raise ValueError('systemd read failed')
    return dict(zip(UNITS, values))


def memory():
    available = next(line for line in Path('/proc/meminfo').read_text().splitlines()
                     if line.startswith('MemAvailable:'))
    return int(available.split()[1])*1024


def collect():
    checks = {'units': read_units, 'node': read_node, 'links': read_links,
              'page': read_page, 'roadmap': read_roadmap,
              'memory': memory, 'disk': lambda: shutil.disk_usage('/var/lib').free}
    sample = {}
    for name, read in checks.items():
        try:
            sample[name] = read()
        except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError,
                StopIteration, subprocess.TimeoutExpired):
            sample[name] = None
    sample['time'] = int(time.time())
    return sample


def evaluate(sample, previous, window=None):
    now = sample['time']
    checks = {name+'-unavailable' for name, value in sample.items() if value is None}
    for unit, state in (sample['units'] or {}).items():
        if state != 'active':
            checks.add('inactive-'+unit)
    for key, low in [('disk', 5*GIB), ('memory', GIB//2)]:
        if sample[key] is not None and sample[key] < low:
            checks.add('low-'+key)
    links = sample['links']
    if links is not None:
        for region in REGIONS:
            if region not in links:
                checks.add('missing-'+region)
            elif not links[region]['lastrecv']:
                if now-links[region]['connected'] > 30:
                    checks.add('silent-'+region)
            elif now-links[region]['lastrecv'] > MAX_SILENCE:
                checks.add('silent-'+region)
    page = sample['page']
    if page and not -5 <= now-page['updated'] <= MAX_PAGE_AGE:
        checks.add('stale-page')
    roadmap = sample['roadmap']
    if roadmap:
        if not roadmap['publisher']:
            checks.add('roadmap-publish-failed')
        if roadmap['expires'] - now <= EXPIRY_WARNING:
            checks.add('roadmap-certificate')
    node = sample['node']
    last = previous.get('last_tip')
    if node:
        if not last or last['tip'] != node['tip'] or last['observed'] > now:
            last = dict(tip=node['tip'], observed=now)
        if node['headers'] > node['height']:
            checks.add('headers-ahead')
        if window and window[0] <= now < window[1] and now-max(window[0], last['observed']) >= MAX_GAP:
            checks.add('block-gap')
        if page:
            if page['height'] != node['height']:
                checks.add('explorer-height')
            elif page['tip'] != node['tip']:
                checks.add('tip-conflict')
    # Allow one refresh cycle for ordinary tip movement and header download.
    soft = {'explorer-height', 'headers-ahead'}
    delayed = soft & checks
    active = (checks - soft) | (delayed & set(previous.get('pending', [])))
    # A failed probe cannot establish recovery of an existing alert.
    dependencies = {
        'node': {'block-gap', 'tip-conflict', 'headers-ahead', 'explorer-height'},
        'links': {kind+'-'+r for r in REGIONS for kind in ('missing', 'silent')},
        'page': {'tip-conflict', 'stale-page', 'explorer-height'},
        'roadmap': {'roadmap-publish-failed', 'roadmap-certificate'},
        'disk': {'low-disk'}, 'memory': {'low-memory'},
        'units': {'inactive-'+unit for unit in UNITS}
    }
    for name, dependent in dependencies.items():
        if sample[name] is None:
            active.update(dependent.intersection(previous.get('active', [])))
    if previous and now-previous['time'] > 180:
        active.add('sampling-gap')
    return dict(sample, last_tip=last, active=sorted(active), pending=sorted(delayed))


def save(path, data):
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as out:
            json.dump(data, out, indent=2)
            out.write('\n')
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def main():
    state = Path(os.environ['STATE_DIRECTORY'])/'health.json'
    old = json.loads(state.read_text()) if state.exists() else {}
    window = None
    if os.getenv('MEGB_EXPECT_BLOCKS'):
        start, end = map(int, os.environ['MEGB_EXPECT_BLOCKS'].split(','))
        if not 0 < end-start <= 86400:
            raise ValueError('Invalid mining window')
        window = (start, end)
    current = evaluate(collect(), old, window)
    save(state, current)
    prior, active = set(old.get('active', [])), set(current['active'])
    for alert in sorted(active - prior):
        print('<3>ALERT '+alert, flush=True)
    for alert in sorted(prior - active):
        print('<5>CLEARED '+alert, flush=True)
    if not old and not active:
        print('<6>Initial sample healthy')
    if active:
        sys.exit(1)


if __name__ == '__main__':
    main()
