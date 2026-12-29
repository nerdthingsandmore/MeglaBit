"""Exercise an authenticated alternate peer and package with a failed private zone."""
from contextlib import contextmanager
from decimal import Decimal
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import socket
from socketserver import BaseRequestHandler, UDPServer
import struct
import subprocess
import sys
import tempfile
from threading import Thread
import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bootstrap_record import DOMAIN, GENESIS, PROFILE, SEED_PIN, SEED_REV, authenticate, encode
from check_mirrors import WALLET_PIN, WALLET_REV, digest, download, serve
from check_revision import inspect, read_files, verify
from seed_config import render

SEED = 'seed.meglabit.test'
PRIMARY = 'download.meglabit.test'
ARCHIVE = 'new.tar.gz'
LOCAL = '127.0.0.1'


def clock():
    return int(time.time())


class Zone(BaseRequestHandler):
    """Respond to the fixture names with a zero TTL or SERVFAIL. Never forward."""
    def handle(self):
        packet, channel = self.request
        end = packet.find(b'\0', 12)
        if end < 0 or end + 5 > len(packet) or packet[4:6] != b'\x00\x01':
            return
        question = packet[12:end+5]
        name = self.server.names.get(question[:-5])
        down = self.server.down
        self.server.events.append((name, down))
        if name is None:
            return
        answer = b''
        if not down and question[-4:] == b'\x00\x01\x00\x01':
            answer = struct.pack('!HHHIH4s', 0xc00c, 1, 1, 0, 4, socket.inet_aton(LOCAL))
        header = packet[:2] + struct.pack('!HHHHH', 0x8182 if down else 0x8580, 1, int(bool(answer)), 0, 0)
        channel.sendto(header + question + answer, self.client_address)


@contextmanager
def zone():
    with UDPServer((LOCAL, 53), Zone) as dns:
        dns.events = []
        dns.down = False
        dns.names = {b''.join(bytes([len(s)]) + s.encode() for s in name.split('.')): name
                     for name in (SEED, PRIMARY)}
        worker = Thread(target=dns.serve_forever, daemon=True)
        worker.start()
        try:
            yield dns
        finally:
            dns.shutdown()
            worker.join(timeout=3)


def install(data, folder, wallet=False):
    pin, revision, expected = (WALLET_PIN, WALLET_REV, 'meglabit-qt-regtest-linux-x86_64') if wallet else (
        SEED_PIN, SEED_REV, 'meglabit-regtest-seed')
    if digest(data) != pin:
        raise ValueError('Wrong package')
    kind, files = read_files(data)
    if kind != expected:
        raise ValueError('Wrong role')
    verify(kind, files, revision)
    folder.mkdir(mode=0o700)
    for program in ('meglabitd', 'meglabit-cli'):
        target = folder / program
        target.write_bytes(files[program])
        target.chmod(0o500)
    return folder


def wait_for(predicate, timeout=30):
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() >= deadline:
            raise TimeoutError('Node did not reach the required state')
        time.sleep(.1)


def port():
    with socket.socket() as s:
        s.bind((LOCAL, 0))
        return s.getsockname()[1]


@contextmanager
def node(programs, data, listen, *, dns=False, connect=0, pair=None):
    data.mkdir(exist_ok=True)
    rpc_port = port()
    while rpc_port == listen:
        rpc_port = port()
    args = ['-regtest', '-datadir='+str(data), '-rpcport='+str(rpc_port)]
    options = ['-listen=1', '-bind='+LOCAL, '-port='+str(listen), '-rpcbind='+LOCAL,
               '-rpcallowip='+LOCAL, '-listenonion=0', '-discover=0', '-dnsseed=0',
               '-dns='+str(int(dns)), '-connect='+str(connect), '-onlynet=ipv4',
               '-dbcache=48', '-maxmempool=32', '-printtoconsole=0']
    if pair:
        assert not dns and not connect
        with (data/'meglabit.conf').open('x') as output:
            output.write(render(listen, rpc_port, *pair))
        args, options = ['-datadir='+str(data)], []
    proc = subprocess.Popen([programs/'meglabitd', *args, *options])

    def rpc(method, *params):
        assert proc.poll() is None
        value = subprocess.check_output([programs/'meglabit-cli', *args, '-rpcclienttimeout=7',
                                         method, *map(str, params)], timeout=10, text=True,
                                        stderr=subprocess.PIPE).strip()
        try:
            return json.loads(value, parse_float=Decimal)
        except ValueError:
            return value

    def started():
        try:
            return rpc('getblockchaininfo')['chain'] == 'regtest'
        except subprocess.CalledProcessError:
            return False

    try:
        wait_for(started)
        assert rpc('getblockhash', 0) == GENESIS
        if pair:
            check_seed(rpc, rpc_port, pair)
        yield rpc
        rpc('stop')
        assert proc.wait(timeout=18) == 0
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def check_seed(rpc, rpc_port, pair):
    wait_for(lambda: rpc('getconnectioncount') == 2)
    expected = {LOCAL+':'+str(p) for p in pair}
    assert {p['addr'] for p in rpc('getpeerinfo') if not p['inbound']} == expected
    assert {p['addednode'] for p in rpc('getaddednodeinfo') if p['connected']} == expected
    assert 'getwalletinfo' not in rpc('help')
    for headers in ({}, {'Authorization': 'Basic dGVzdDp0ZXN0'}):
        request = HTTPConnection(LOCAL, rpc_port, timeout=5)
        try:
            request.request('POST', '/', b'{"method":"getblockcount","params":[],"id":1}', headers)
            assert request.getresponse().status == 401
        finally:
            request.close()


def named_download(port_number):
    conn = HTTPConnection(PRIMARY, port_number, timeout=5)
    try:
        conn.request('GET', '/'+ARCHIVE)
        reply = conn.getresponse()
        assert reply.status == 200 and digest(reply.read(8*1024*1024)) == SEED_PIN
    finally:
        conn.close()


def measure(rpc, checkpoint, txid, index, height):
    if rpc('getblockhash', checkpoint[0]) != checkpoint[1]:
        raise ValueError('Checkpoint mismatch')
    chain = rpc('getblockchaininfo')
    assert chain['blocks'] == chain['headers'] == height
    output = rpc('gettxout', txid, index)
    assert output['value'] == Decimal('1.00000001') and not output['coinbase']
    assert output['confirmations'] == height - checkpoint[0] + 1
    utxo = rpc('gettxoutsetinfo')
    assert chain['bestblockhash'] == utxo['bestblock'] == output['bestblock']
    assert rpc('verifychain', 4, 0) is True
    return dict(tip=chain['bestblockhash'], work=chain['chainwork'], height=height,
                utxo=utxo['hash_serialized_3'], outputs=utxo['txouts'],
                confirmations=output['confirmations'])


def recover(card, signature, trust, checkpoint, folder):
    route = authenticate(card, signature, trust, checkpoint, clock())
    package = download(route.mirror, ARCHIVE, SEED_PIN)
    route.check_time(clock())
    return route, install(package, folder)


def check_wrong_branch(root, alternate, alternate_port, payout, envelope, key, checkpoint, txid, index):
    """An authenticated route can point to a node that has drifted since signing."""
    competing = alternate('generatetoaddress', 106, payout)[-1]
    assert alternate('getblockhash', 102) != checkpoint[1]
    card, signature = envelope
    route, programs = recover(card, signature, key, checkpoint, root/'other-programs')
    assert route.peer == alternate_port
    target = LOCAL+':'+str(route.peer)
    with node(programs, root/'quarantine', port(), connect=target) as client:
        wait_for(lambda: client('getbestblockhash') == competing)
        peer, = client('getpeerinfo')
        assert peer['addr'] == target and not peer['inbound']
        assert client('getblockcount') == 106 and client('verifychain', 4, 0) is True
        assert client('gettxout', txid, index) in (None, '')
        try:
            measure(client, checkpoint, txid, index, 106)
        except ValueError as error:
            assert str(error) == 'Checkpoint mismatch'
        else:
            raise AssertionError('Divergent view passed the recovery check')
    print('PASS a valid signature and a longer competing chain still failed the retained checkpoint')


def run(wallet_archive, seed_archive, root):
    inspect(wallet_archive, WALLET_REV, WALLET_PIN)
    inspect(seed_archive, SEED_REV, SEED_PIN)
    package = seed_archive.read_bytes()
    wallet = install(wallet_archive.read_bytes(), root/'wallet', wallet=True)
    seed = install(package, root/'seed')
    primary, backup = root/'primary', root/'backup'
    primary.mkdir()
    backup.mkdir()
    (primary/ARCHIVE).write_bytes(package)
    signing = Ed25519PrivateKey.generate()
    trusted_key = signing.public_key()
    peer_port = port()
    with zone() as dns, serve(backup, '.tar.gz') as mirror, node(
            seed, root/'survivor', peer_port, dns=True) as survivor, node(
            seed, root/'alternate', alternate_port := port()) as alternate:
        first_port = port()
        named = SEED+':'+str(first_port)
        with serve(primary, '.tar.gz') as web, node(wallet, root/'origin', first_port) as origin:
            named_download(web)
            survivor('addnode', named, 'onetry')
            wait_for(lambda: survivor('getconnectioncount') == 1)
            assert all((name, False) in dns.events for name in (PRIMARY, SEED))
            payout = origin('getnewaddress')
            origin('generatetoaddress', 101, payout)
            txid = origin('sendtoaddress', origin('getnewaddress'), '1.00000001')
            block, = origin('generatetoaddress', 1, payout)
            checkpoint = (102, block)
            wait_for(lambda: survivor('getbestblockhash') == block)
            tx, = [tx for tx in origin('getblock', block, 2)['tx'] if tx['txid'] == txid]
            index, = [v['n'] for v in tx['vout'] if v['value'] == Decimal('1.00000001')]
            initial = measure(origin, checkpoint, txid, index, 102)
            assert initial == measure(survivor, checkpoint, txid, index, 102)
            now = clock()
            fields = dict(PROFILE, issued=now, expires=now+300, mirror=mirror, height=102, block=block)
            card = encode(dict(fields, peer=peer_port))
            signature = signing.sign(DOMAIN + card)
            other = encode(dict(fields, peer=alternate_port))
            alternate_record = (other, signing.sign(DOMAIN + other))
            del signing
            dns.down = True
        wait_for(lambda: survivor('getconnectioncount') == 0)
        print('PASS named peer and download, payment confirmed across both nodes at 102')
        survivor('addnode', named, 'onetry')
        wait_for(lambda: (SEED, True) in dns.events)
        assert not survivor('getconnectioncount')
        try:
            named_download(web)
        except socket.gaierror:
            assert (PRIMARY, True) in dns.events
        else:
            raise AssertionError('Expected failure of primary lookup')
        print('PASS resolver returned SERVFAIL for both names with origin and primary mirror offline')
        destination = root/'recovered'
        for invalid in (None, package[:512], package[:-1]+bytes([package[-1] ^ 1])):
            if invalid is not None:
                (backup/ARCHIVE).write_bytes(invalid)
            try:
                recover(card, signature, trusted_key, checkpoint, destination)
            except ValueError as error:
                assert str(error) == ('Download failed' if invalid is None else 'Package does not match pin')
                assert not destination.exists()
            else:
                raise AssertionError('Unexpected installation')
        print('PASS missing, incomplete and altered backups left no installed programs')
        (backup/ARCHIVE).write_bytes(package)
        tip = survivor('generatetoaddress', 3, payout)[-1]
        outage = measure(survivor, checkpoint, txid, index, 105)
        before = len(dns.events)
        check_wrong_branch(root, alternate, alternate_port, payout, alternate_record, trusted_key,
                           checkpoint, txid, index)
        assert survivor('getbestblockhash') == tip and survivor('getconnectioncount') == 0
        started = time.monotonic()
        route, programs = recover(card, signature, trusted_key, checkpoint, destination)
        target = LOCAL+':'+str(route.peer)
        assert not (root/'fresh').exists()
        route.check_time(clock())
        with node(programs, root/'fresh', port(), connect=target) as fresh:
            wait_for(lambda: fresh('getbestblockhash') == tip)
            recovery_ms = round((time.monotonic()-started)*1000)
            peer, = fresh('getpeerinfo')
            assert peer['addr'] == target and not peer['inbound'] and peer['lastrecv'] > 0
            assert len(dns.events) == before and dns.down
            assert measure(fresh, checkpoint, txid, index, 105) == outage
            print('PASS fresh wallet-free node recovered from backup with one numeric peer and zero DNS requests')
            dns.down = False
            with serve(primary, '.tar.gz') as restored, node(wallet, root/'origin', first_port) as origin:
                assert origin('getblockcount') == 102
                named_download(restored)
                survivor('addnode', named, 'onetry')
                wait_for(lambda: origin('getbestblockhash') == tip)
                assert all((name, False) in dns.events[before:] for name in (PRIMARY, SEED))
                assert origin('gettransaction', txid)['confirmations'] == 4
                assert all(measure(rpc, checkpoint, txid, index, 105) == outage
                           for rpc in (origin, survivor, fresh))
                print('PASS restored names, three matching chains, payment and unspent outputs at 105')
                with node(programs, root/'paired', port(), pair=(first_port, peer_port)) as paired:
                    wait_for(lambda: paired('getbestblockhash') == tip)
                    assert measure(paired, checkpoint, txid, index, 105) == outage
                    print('PASS file-only two-peer configuration, wallet-free RPC and two unauthorized requests denied')
                    assert origin('setnetworkactive', 'false') is False
                    wait_for(lambda: paired('getconnectioncount') == 1)
                    assert paired('getpeerinfo')[0]['addr'] == target
                    next_tip, = survivor('generatetoaddress', 1, payout)
                    wait_for(lambda: paired('getbestblockhash') == next_tip)
                    assert origin('getbestblockhash') == tip
                    final = measure(paired, checkpoint, txid, index, 106)
                    assert origin('setnetworkactive', 'true') is True
                    retry = time.monotonic()
                    wait_for(lambda: paired('getconnectioncount') == 2, timeout=80)
                    wait_for(lambda: origin('getbestblockhash') == next_tip)
                    reconnect_ms = round((time.monotonic()-retry)*1000)
                    assert origin('getconnectioncount') == 1 and origin('getpeerinfo')[0]['inbound']
                    assert all(measure(rpc, checkpoint, txid, index, 106) == final
                               for rpc in (origin, survivor, fresh))
                    print('PASS continued through one configured peer, reconnected automatically and matched four nodes')
                return dict(initial=initial, recovered=outage, peers=1, recovery_queries=0,
                            recovery_ms=recovery_ms, rejected_height=106, final_nodes=4, configured_peers=2,
                            final=final, reconnect_ms=reconnect_ms)


if __name__ == '__main__':
    if (not __debug__ or os.geteuid() == 0 or socket.if_nameindex() != [(1, 'lo')] or
            Path('/etc/resolv.conf').read_text() != 'nameserver 127.0.0.1\noptions attempts:1 timeout:1\n'):
        sys.exit('Run via check_dns_outage.sh with assertions enabled')
    os.umask(0o077)
    with tempfile.TemporaryDirectory(dir='/dev/shm') as scratch:
        print(json.dumps(run(Path(sys.argv[1]), Path(sys.argv[2]), Path(scratch)), sort_keys=True))
