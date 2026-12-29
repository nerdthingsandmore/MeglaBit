"""Disposable HTTPS mirrors and temporary signed test metadata. Never a release signer."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from http.client import HTTPSConnection, HTTPException
from http.server import BaseHTTPRequestHandler, HTTPServer
import ipaddress
import json
import os
from pathlib import Path
import socket
import ssl
import sys
import tempfile
from threading import Thread

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519
from cryptography.x509.oid import NameOID

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_revision import read_files, verify

HOST = '127.0.0.1'
DOMAIN = b'MeglaBit/private-delivery-regtest-only/v1\0'
PIN = 'b4747d504dafa1fd4c7ae7934d61619356f979b064e6743191a3ad6625f4517d'
REV = '8e52aa5d75d101bb373116dd6fc317bf21c0b7eb'
NAME = 'meglabit-regtest-8e52aa5-linux-x86_64.tar.gz'
SIZE = 17206283
PACKAGE = '/'+NAME
META = '/trial.json'
SIG = '/trial.sig'


def manifest(**changes):
    # A fixed test clock and exact bytes allow stale and mixed metadata tests.
    record = dict(purpose='private delivery test only', network='meglabitreg',
                  source=REV, platform='ubuntu-24.04-x86_64', artifact=NAME,
                  bytes=SIZE, sha256=PIN, sequence=2, expires=1800003600)
    record.update(changes)
    return (json.dumps(record, sort_keys=True, separators=(',',':'))+'\n').encode('ascii')


def tls(directory):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Local delivery test')])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now-timedelta(minutes=1)).not_valid_after(now+timedelta(minutes=15))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(HOST))]), False)
            .sign(key, hashes.SHA256()))
    pem = cert.public_bytes(serialization.Encoding.PEM)
    path = directory/'loopback.pem'
    path.write_bytes(pem+key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(path)
    path.unlink()
    client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    client.load_verify_locations(cadata=pem.decode('ascii'))
    return server, client


@contextmanager
def mirror(directory, data, *, cut_package_at=None):
    server_context, client = tls(directory)
    visits = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            visits.append(self.path)
            status, body = data.get(self.path, (503, b''))
            self.send_response(status)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            if self.path == PACKAGE and cut_package_at is not None:
                # Advertise the correct length and close the stream mid-transfer.
                assert 0 < cut_package_at < len(body)
                body = body[:cut_package_at]
                self.close_connection = True
            try:
                self.wfile.write(body)
            except (OSError, ssl.SSLError):
                pass

        def log_message(self, *args):
            pass

    with HTTPServer((HOST, 0), Handler) as httpd:
        httpd.socket = server_context.wrap_socket(httpd.socket, server_side=True)
        thread = Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            yield (httpd.server_port, client), visits
        finally:
            httpd.shutdown()
            thread.join(timeout=3)
            assert not thread.is_alive()


def fetch(origin, path, limit):
    port, context = origin
    conn = HTTPSConnection(HOST, port, timeout=5, context=context)
    try:
        conn.request('GET', path)
        with conn.getresponse() as reply:
            lengths = reply.headers.get_all('Content-Length', [])
            if reply.status != 200 or len(lengths) != 1 or not lengths[0].isdigit() or reply.getheader('Transfer-Encoding'):
                raise ValueError('response')
            n = int(lengths[0])
            if not 0 < n <= limit:
                raise ValueError('size')
            data = reply.read(limit+1)
            if len(data) != n:
                raise ValueError('incomplete')
            return data
    finally:
        conn.close()


def accept(origin, public, now):
    raw = fetch(origin, META, 1024)
    signature = fetch(origin, SIG, 64)
    public.verify(signature, DOMAIN+raw)
    # Restrict this rehearsal to one known archive and exactly one metadata record.
    if raw != manifest() or now >= json.loads(raw)['expires']:
        raise ValueError('metadata')
    archive = fetch(origin, PACKAGE, SIZE)
    if len(archive) != SIZE or sha256(archive).hexdigest() != PIN:
        raise ValueError('archive')
    root, files = read_files(archive)
    if root != 'meglabit-qt-regtest-linux-x86_64' or verify(root, files, REV) != 3:
        raise ValueError('contents')
    return archive


def run(archive, folder):
    assert archive.stat().st_size == SIZE
    blob = archive.read_bytes()
    assert sha256(blob).hexdigest() == PIN
    signing = ed25519.Ed25519PrivateKey.generate()
    public = signing.public_key()
    alternate = ed25519.Ed25519PrivateKey.generate()
    now = 1800000000

    def signed(raw, signer=signing):
        return {META: (200,raw), SIG: (200,signer.sign(DOMAIN+raw)), PACKAGE: (200,blob)}

    good = signed(manifest())
    primary, backup = good.copy(), good.copy()
    current = folder/'verified-test-copy'
    staging = folder/'partial'
    with mirror(folder, primary) as (a, visits), mirror(folder, backup) as (b, _):
        def recover(origins, clock=now):
            for origin in origins:
                try:
                    data = accept(origin, public, clock)
                except (ValueError, HTTPException, OSError, InvalidSignature):
                    continue
                staging.write_bytes(data)
                staging.replace(current)
                return origin
            return None

        assert recover([a]) == a and current.read_bytes() == blob
        assert recover([b]) == b and current.read_bytes() == blob
        print('PASS both HTTPS sources, detached test signature, nine files and three program labels')
        rejected = []
        cases = {
            'unsigned': {SIG:(404,b'')},
            'other-key': signed(manifest(), alternate),
            'wrong-digest': signed(manifest(sha256='0'*64)),
            'old-sequence': signed(manifest(sequence=1)),
            'other-chain': signed(manifest(network='testnet')),
            'other-build': signed(manifest(source='0'*40)),
            'other-platform': signed(manifest(platform='windows')),
            'duplicate-key': signed(b'{"sequence":2,'+manifest()[1:]),
            'changed-record': {META:(200,manifest(bytes=SIZE-1))},
            'too-large': {META:(200,b'x'*1025)},
            'redirect': {META:(302,b'')},
            'damaged': {PACKAGE:(200,bytes([blob[0]^1])+blob[1:])},
            'short': {PACKAGE:(200,blob[:75])},
            'extra-byte': {PACKAGE:(200,blob+b'x')},
            'unavailable': {META:(503,b'')},
        }
        inode = current.stat().st_ino
        for name, change in cases.items():
            primary.update(good)
            primary.update(change)
            visits.clear()
            assert recover([a]) is None, name
            if name not in ('damaged','short','extra-byte'):
                assert PACKAGE not in visits, name
            assert current.stat().st_ino == inode and not staging.exists()
            rejected.append(name)
        primary.update(good)
        assert recover([(a[0],b[1])]) is None  # certificate from the other source
        assert recover([a,b], 1800003600) is None
        assert current.stat().st_ino == inode and current.read_bytes() == blob
        rejected.extend(['other-certificate','expired'])
        print('PASS',len(rejected),'negative cases, last verified copy preserved')
        for fault in ('other-key','short','unavailable'):
            primary.update(good)
            primary.update(cases[fault])
            assert recover([a,b]) == b and current.read_bytes() == blob
        primary.update(good)
    assert recover([a,b]) is None and current.read_bytes() == blob
    print('PASS three recoveries from backup and preservation on complete outage')
    return dict(archive_sha256=PIN, source=REV, ephemeral=True, local=True, origins=2,
                refused=rejected, recoveries=3, outage=True, size=SIZE,
                test_key=sha256(public.public_bytes_raw()).hexdigest())


if __name__ == '__main__':
    if not __debug__ or os.geteuid()==0 or socket.if_nameindex()!=[(1,'lo')]:
        sys.exit('Use an unprivileged loopback-only network with assertions enabled')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    os.umask(0o077)
    with tempfile.TemporaryDirectory(dir='/dev/shm') as name:
        folder = Path(name)
        report = run(parser.parse_args().archive, folder)
    assert not folder.exists()
    print(json.dumps(report, sort_keys=True))
