"""Private package delivery and rollback exercise. Require a loopback-only namespace."""
import argparse
from contextlib import contextmanager
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
import socket
import sys
import tempfile
from threading import Thread

# The documented command uses -I. Import the checker beside this script.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_revision import read_files, verify

PRIOR = {
    '.zip': ('meglabit-regtest-win64', '5a5a5d2b7b18d1bebb7fac1d3b198df2ee264539',
             'ac42bf58e01bb3ee2cab80b76e9037e85ab34f199263171e48fd1e17c032bafc'),
    '.tar.gz': ('meglabit-regtest-seed', '18e31b66aeffb58a2c12c124d841e61ba511ff4f',
                '88c4ddf091bda5da83db412ada78159b184948a41cc9583fa1be226f9d058fe3'),
}
LIMIT = 64*1024*1024
WALLET_PIN = 'c4835f347671c4bb6d84c42a3471133aaeb5a3f0fc661cb1761e296754fb8c9b'
WALLET_REV = 'e8c6d819c5f7f703c71c3a0a303232e973a7254a'


def digest(data):
    return sha256(data).hexdigest()


@contextmanager
def serve(directory, extension):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path not in ('/old'+extension, '/new'+extension):
                self.send_error(404)
                return
            path = directory/self.path[1:]
            if not path.exists():
                self.send_error(503)
                return
            data = path.read_bytes()
            self.send_response(200)
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    with HTTPServer(('127.0.0.1', 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join(timeout=3)


def download(port, name, expected):
    conn = HTTPConnection('127.0.0.1', port, timeout=8)
    try:
        conn.request('GET', '/'+name)
        reply = conn.getresponse()
        if reply.status != 200:
            raise ValueError('Download failed')
        length = int(reply.getheader('Content-Length', '-1'))
        if not 0 < length <= LIMIT:
            raise ValueError('Unexpected length')
        data = reply.read(LIMIT+1)
        if len(data) != length or digest(data) != expected:
            raise ValueError('Package does not match pin')
        return data
    finally:
        conn.close()


def run(old, new, pin, expected_source=None, *, desktop=False):
    assert [name for _, name in socket.if_nameindex()] == ['lo']
    assert os.geteuid() != 0
    ext, = [suffix for suffix in PRIOR if old.name.endswith(suffix) and new.name.endswith(suffix)]
    package, prior, known_pin = PRIOR[ext]
    if desktop:
        assert ext == '.tar.gz' and expected_source is not None
        package, prior, known_pin = 'meglabit-qt-regtest-linux-x86_64', WALLET_REV, WALLET_PIN
    pins = {'old': known_pin, 'new': pin}
    assert pins['old'] != pins['new']
    sources = {'old': prior, 'new': expected_source}
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        primary, backup = root/'a', root/'b'
        current = root/('active'+ext)
        primary.mkdir()
        backup.mkdir()
        for version, path in [('old', old), ('new', new)]:
            assert path.stat().st_size <= LIMIT
            data = path.read_bytes()
            assert digest(data) == pins[version]
            kind, files = read_files(data)
            assert kind == package
            if sources[version] is None:
                sources[version] = files['SOURCE'].decode().strip()
            verify(kind, files, sources[version])
            for folder in (primary, backup):
                (folder/(version+ext)).write_bytes(data)
        assert sources['new'] != sources['old']

        def switch(ports, version):
            for port in ports:
                try:
                    data = download(port, version+ext, pins[version])
                except (OSError, HTTPException, ValueError):
                    continue
                kind, files = read_files(data)
                assert kind == package
                verify(kind, files, sources[version])
                temp = root/('candidate'+ext)
                temp.write_bytes(data)
                assert digest(temp.read_bytes()) == pins[version]
                temp.replace(current)
                return port
            raise RuntimeError('No verified package')

        with serve(backup, ext) as b:
            with serve(primary, ext) as a:
                for version in pins:
                    name = version+ext
                    assert download(a, name, pins[version]) == download(b, name, pins[version])
                assert switch([a, b], 'old') == a
                print('PASS private primary and backup delivery for both versions')
                first = primary/('new'+ext)
                other = backup/('new'+ext)
                first.write_bytes(b'incomplete')
                try:
                    switch([a], 'new')
                except RuntimeError:
                    assert digest(current.read_bytes()) == pins['old']
                else:
                    raise AssertionError('Accepted partial download')
                assert switch([a, b], 'new') == b
                assert digest(current.read_bytes()) == pins['new']
                print('PASS rejected incomplete primary, preserved prior files, then recovered from backup')
                first.write_bytes((primary/('old'+ext)).read_bytes())
                before = current.stat().st_ino
                other.unlink()
                try:
                    switch([a, b], 'new')
                except RuntimeError:
                    assert current.stat().st_ino == before and digest(current.read_bytes()) == pins['new']
                else:
                    raise AssertionError('Accepted a stale package')
                other.write_bytes(new.read_bytes())
                assert switch([a, b], 'new') == b
                assert digest(current.read_bytes()) == pins['new']
                print('PASS stale primary and unavailable backup preserved active version, then backup recovered')
            assert switch([a, b], 'old') == b
            assert digest(current.read_bytes()) == pins['old']
            print('PASS package rollback while primary offline')


if __name__ == '__main__':
    if not __debug__:
        sys.exit('Run with assertions enabled')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--desktop', action='store_true', help='compare the Ubuntu desktop archives')
    parser.add_argument('old', type=Path)
    parser.add_argument('new', type=Path)
    parser.add_argument('pin')
    parser.add_argument('revision', nargs='?')
    args = parser.parse_args()
    if args.desktop and not args.revision:
        parser.error('--desktop requires the new full revision')
    run(args.old, args.new, args.pin, args.revision, desktop=args.desktop)
