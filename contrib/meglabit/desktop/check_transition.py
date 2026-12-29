"""Private regtest only. Rehearse an Ubuntu wallet update and recovery on copies."""
import argparse
from contextlib import contextmanager
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'staging'))
import check_private_delivery as trial
from check_revision import DESKTOP, read_files, verify

PRIOR_REV = 'e8c6d819c5f7f703c71c3a0a303232e973a7254a'
PRIOR_PIN = 'c4835f347671c4bb6d84c42a3471133aaeb5a3f0fc661cb1761e296754fb8c9b'
GENESIS = '7a6e4d7e0a7c97071c2ca945dc5a9be1e8f476171eabdd819b2af84ba1636c39'
DEPOSIT = Decimal('5.00000009')
PAYMENTS = tuple(map(Decimal, ('1.00000001', '2.00000003', '0.50000001')))
PORTS = set()


def digest(data):
    return sha256(data).hexdigest()


def pinned(path, pin):
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= 32000000:
        raise ValueError('archive file')
    data = path.read_bytes()
    if digest(data) != pin:
        raise ValueError('archive checksum')
    return data


def install(folder, data, revision):
    # Only the two private Linux packages are permitted. Never extract paths from an archive.
    if (revision, digest(data)) not in {(PRIOR_REV, PRIOR_PIN), (trial.REV, trial.PIN)}:
        raise ValueError('wrong package')
    name, files = read_files(data)
    assert name == 'meglabit-qt-regtest-linux-x86_64' and verify(name, files, revision) == 3
    folder.mkdir()
    for program in DESKTOP:
        target = folder/program
        target.write_bytes(files[program])
        target.chmod(0o500)
        assert target.read_bytes() == files[program]


def download(root, old, new):
    # Use only the existing fixed-clock, temporary test metadata and private HTTPS sources.
    key = Ed25519PrivateKey.generate()
    public = key.public_key()
    raw = trial.manifest()
    good = {trial.META: (200, raw), trial.SIG: (200, key.sign(trial.DOMAIN+raw)),
            trial.PACKAGE: (200, new)}
    bad = good.copy()
    damaged = bytes([new[0] ^ 1]) + new[1:]
    old_error = 'size' if len(old) > len(new) else 'archive'
    with trial.mirror(root, bad) as (a, visits):
        for payload, rejection in ((old, old_error), (new[:4096], 'archive'), (damaged, 'archive')):
            bad[trial.PACKAGE] = (200, payload)
            try:
                trial.accept(a, public, 1800000000)
            except ValueError as exc:
                assert str(exc) == rejection
            else:
                raise AssertionError('unexpected update approval')
            assert not (root/'current').exists()
        assert visits.count(trial.PACKAGE) == 3
    with trial.mirror(root, good, cut_package_at=4096) as (cut, visits):
        try:
            trial.accept(cut, public, 1800000000)
        except ValueError as exc:
            assert str(exc) == 'incomplete'
        else:
            raise AssertionError('interrupted download accepted')
        assert visits.count(trial.PACKAGE) == 1 and not (root/'current').exists()
    with trial.mirror(root, good) as (b, backup):
        accepted = trial.accept(b, public, 1800000000)
        assert backup.count(trial.PACKAGE) == 1
        install(root/'current', accepted, trial.REV)
    print('PASS older, short, corrupt and interrupted downloads rejected, fallback verified and staged')


def port():
    while True:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            value = sock.getsockname()[1]
        if value not in PORTS:
            PORTS.add(value)
            return value


def wait(process, condition):
    end = time.monotonic()+45
    while time.monotonic() < end:
        if process.poll() is not None:
            raise RuntimeError('test node stopped early')
        if condition():
            return
        time.sleep(.12)
    raise TimeoutError('private node did not synchronize')


@contextmanager
def start(programs, folder, peer=None):
    folder.mkdir(exist_ok=True)
    opts = ['-regtest', '-datadir='+str(folder), '-rpcport='+str(port())]
    flags = ['-server=1', '-rpcbind=127.0.0.1', '-rpcallowip=127.0.0.1', '-connect=0',
             '-listenonion=0', '-discover=0', '-dnsseed=0', '-upnp=0', '-natpmp=0', '-keypool=32']
    if peer:
        flags += ['-listen=0', '-splash=0', '-choosedatadir=0']
        binary = 'meglabit-qt'
    else:
        endpoint = '127.0.0.1:'+str(port())
        flags.append('-bind='+endpoint)
        binary = 'meglabitd'

    def rpc(method, *values, error=None):
        # Pass even disposable passphrases through stdin. Do not echo arguments or error text.
        result = subprocess.run([programs/'meglabit-cli', *opts, '-stdin', method],
                                input=''.join(str(v)+'\n' for v in values),
                                text=True, capture_output=True, timeout=12)
        if error is not None:
            assert result.returncode and f'error code: {error}\n' in result.stderr, method
            return
        if result.returncode:
            raise RuntimeError(method, result.returncode)
        try:
            return json.loads(result.stdout, parse_float=Decimal)
        except ValueError:
            return result.stdout.strip()

    def ready():
        try:
            return rpc('getblockchaininfo')['chain'] == 'regtest'
        except RuntimeError:
            return False

    with subprocess.Popen([programs/binary, *opts, *flags],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as proc:
        try:
            wait(proc, ready)
            assert (folder/'regtest/.cookie').stat().st_mode & 0o777 == 0o600
            assert rpc('getblockhash', 0) == GENESIS
            assert Path(f'/proc/{proc.pid}/exe').resolve() == programs/binary
            if peer:
                title = subprocess.check_output(['xdotool','search','--sync','--onlyvisible',
                                                 '--name','MeglaBit.*REGTEST','getwindowname'],
                                                timeout=15, text=True)
                assert 'TEST FUNDS ONLY' in title
                rpc('addnode', peer.endpoint, 'onetry')
                wait(proc, lambda: rpc('getconnectioncount') == 1 and
                     rpc('getbestblockhash') == peer('getbestblockhash'))
            else:
                rpc.endpoint = endpoint
            rpc.wait = lambda condition: wait(proc, condition)
            yield rpc
            rpc('stop')
            assert proc.wait(timeout=25) == 0
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def restore(folder, data, expected):
    if digest(data) != expected:
        raise ValueError('backup checksum')
    folder.mkdir()
    wallet = folder/'regtest/wallets'
    wallet.mkdir(parents=True)
    with (wallet/'wallet.dat').open('xb') as out:
        out.write(data)


def backup(node, name):
    assert node('getwalletinfo')['unlocked_until'] == 0
    node('backupwallet', name)
    assert name.is_file() and not name.is_symlink()
    return digest(name.read_bytes())


def atomic(value):
    scaled = value * 100000000
    assert scaled == int(scaled)
    return int(scaled)


def check(wallet, peer, address, deposit, payments, rescan=False):
    height = 102 + len(payments)
    assert peer('getblockcount') == height
    assert wallet('getbestblockhash') == peer('getbestblockhash')
    if rescan:
        result = wallet('rescanblockchain', 0, height)
        assert (result['start_height'], result['stop_height']) == (0, height)
    assert wallet('getaddressinfo', address)['ismine']
    assert wallet('getwalletinfo')['unlocked_until'] == 0
    received = wallet('gettransaction', deposit)
    assert received['amount'] == DEPOSIT and received['confirmations'] == height-101
    expected = DEPOSIT
    history = [line['txid'] for line in wallet('listtransactions', '*', 100)
               if line['category'] == 'send']
    assert sorted(history) == sorted(p['txid'] for p in payments)
    for n, payment in enumerate(payments):
        target, txid = payment['target'], payment['txid']
        sent, credited = wallet('gettransaction', txid), peer('gettransaction', txid)
        assert -sent['amount'] == credited['amount'] == PAYMENTS[n]
        assert peer('getreceivedbyaddress', target) == PAYMENTS[n]
        assert sent['confirmations'] == credited['confirmations'] == height-102-n
        assert -sent['fee'] == payment['fee'] > 0
        expected -= PAYMENTS[n] + payment['fee']
    assert wallet('getbalance') == expected
    change, = wallet('listunspent')
    assert change['txid'] == (payments[-1]['txid'] if payments else deposit)
    assert change['spendable'] and change['amount'] == expected
    assert peer('gettxout', change['txid'], change['vout'])['value'] == expected
    assert not wallet('getrawmempool') and not peer('getrawmempool')
    return atomic(expected)


def pay(wallet, peer, miner, secret, payments):
    target = peer('getnewaddress')
    assert target.startswith('meglabitreg:')
    amount = PAYMENTS[len(payments)]
    source, = wallet('listunspent')
    wallet('sendtoaddress', target, amount, error=-13)
    wallet('walletpassphrase', secrets.token_hex(32), 10, error=-14)
    assert wallet('getwalletinfo')['unlocked_until'] == 0 and not wallet('getrawmempool')
    wallet('walletpassphrase', secret, 60)
    try:
        txid = wallet('sendtoaddress', target, amount)
    finally:
        wallet('walletlock')
    peer.wait(lambda: txid in peer('getrawmempool'))
    tip, = peer('generatetoaddress', 1, miner)
    wallet.wait(lambda: wallet('getbestblockhash') == tip)
    sent = wallet('gettransaction', txid)
    spent, = peer('decoderawtransaction', sent['hex'])['vin']
    assert (spent['txid'], spent['vout']) == (source['txid'], source['vout'])
    assert not peer('gettxout', spent['txid'], spent['vout'])
    payments.append(dict(txid=txid, target=target, fee=-sent['fee']))


def run(root, old, new):
    previous, current = root/'previous', root/'current'
    active = root/'active'
    original = active/'regtest/wallets/wallet.dat'
    before, after = root/'before.dat', root/'after.dat'
    secret = secrets.token_hex(32)
    payments = []
    install(previous, old, PRIOR_REV)
    with start(previous, root/'peer') as peer:
        miner = peer('getnewaddress')
        peer('generatetoaddress', 101, miner)
        with start(previous, active, peer) as wallet:
            wallet('encryptwallet', secret)
            address = wallet('getnewaddress')
            assert address.startswith('meglabitreg:')
            deposit = peer('sendtoaddress', address, DEPOSIT)
            tip, = peer('generatetoaddress', 1, miner)
            wallet.wait(lambda: wallet('getbestblockhash') == tip)
            check(wallet, peer, address, deposit, payments)
            pre = backup(wallet, before)
        unchanged = digest(original.read_bytes())
        print('PASS previous Qt build encrypted, funded and backed up')
        download(root, old, new)
        for where, data, failure in [(active, before.read_bytes(), FileExistsError),
                                     (root/'broken', before.read_bytes()[:-1], ValueError)]:
            try:
                restore(where, data, pre)
            except failure:
                pass
            else:
                raise AssertionError('invalid recovery accepted')
        assert not (root/'broken').exists() and unchanged == digest(original.read_bytes())
        print('PASS original protected and damaged backup refused')
        with start(current, active, peer) as wallet:
            check(wallet, peer, address, deposit, payments)
            pay(wallet, peer, miner, secret, payments)
            first = check(wallet, peer, address, deposit, payments)
            post = backup(wallet, after)
        unchanged = digest(original.read_bytes())
        print('PASS updated Qt wallet retained deposit and confirmed first spend')
        # Never open an upgraded wallet or chain database with the older client.
        fallback = root/'fallback'
        restore(fallback, before.read_bytes(), pre)
        with start(previous, fallback, peer) as wallet:
            assert check(wallet, peer, address, deposit, payments, rescan=True) == first
            pay(wallet, peer, miner, secret, payments)
            second = check(wallet, peer, address, deposit, payments)
        print('PASS earlier build recovered the first spend from chain and confirmed the second')
        restored = root/'return'
        restore(restored, after.read_bytes(), post)
        with start(current, restored, peer) as wallet:
            assert check(wallet, peer, address, deposit, payments, rescan=True) == second
            pay(wallet, peer, miner, secret, payments)
            third = check(wallet, peer, address, deposit, payments)
        assert digest(original.read_bytes()) == unchanged
        assert digest(before.read_bytes()) == pre and digest(after.read_bytes()) == post
        print('PASS current build recovered the second spend and confirmed the third')
        with start(current, active, peer) as wallet:
            assert check(wallet, peer, address, deposit, payments) == third
            tip = wallet('getbestblockhash')
        assert peer('getblockcount') == 105
        print('PASS original upgraded wallet caught up with all three confirmed payments')
    return dict(network='regtest', prior=PRIOR_REV, current=trial.REV, qt_starts=5,
                rejected_downloads=4, rejected_restores=2, rescans=2, height=105,
                deposit_txid=deposit, deposit_atomic=atomic(DEPOSIT),
                amounts_atomic=list(map(atomic, PAYMENTS)), total_sent_atomic=atomic(sum(PAYMENTS)),
                fees_atomic=[atomic(p['fee']) for p in payments], balances_atomic=[first, second, third],
                payments=[p['txid'] for p in payments], tip=tip)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('earlier', type=Path)
    parser.add_argument('current', type=Path)
    args = parser.parse_args()
    if not __debug__ or os.geteuid() == 0 or [n for _, n in socket.if_nameindex()] != ['lo']:
        sys.exit('Requires assertions, non-root and an isolated loopback network')
    os.umask(0o077)
    with tempfile.TemporaryDirectory(dir='/tmp') as work:
        root = Path(work)
        (root/'runtime').mkdir()
        os.environ.update(HOME=work, XDG_CONFIG_HOME=str(root/'.config'),
                          XDG_RUNTIME_DIR=str(root/'runtime'), QT_QPA_PLATFORM='xcb')
        result = run(root, pinned(args.earlier, PRIOR_PIN), pinned(args.current, trial.PIN))
    assert not root.exists()
    print(json.dumps(result, sort_keys=True))
