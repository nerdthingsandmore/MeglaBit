"""Historical proof through a first offline block, with no network calls or wallet."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root/'test/functional'))
from test_framework.messages import CBlock

if not __debug__ or os.geteuid() == 0 or socket.if_nameindex() != [(1, 'lo')]:
    sys.exit('Use an isolated loopback namespace as an unprivileged user')

fixtures = root/'test/fixtures/meglabit/quicknet'
expected = json.loads((fixtures/'rehearsal-v2.json').read_text())
record = json.loads((fixtures/'api.drand.sh-34930100.json').read_text())
proof = (b'MBQR0002' + record['round'].to_bytes(8, 'big')
         + bytes.fromhex(record['signature']+record['randomness']))
daemon = root/'build/megb-dev/src/meglabit-coldtest'


def parse_block(handle):
    assert handle.read(4) == b'MBR1'
    length = int.from_bytes(handle.read(4), 'little')
    assert 80 < length < 10000
    data = handle.read(length)
    block = CBlock()
    block.deserialize(BytesIO(data))
    assert block.is_valid() and block.serialize() == data
    return block


def inspect(path):
    with path.open('rb') as handle:
        genesis, first = parse_block(handle), parse_block(handle)
        assert not handle.read(8).strip(b'\0')
    assert genesis.serialize().hex() == expected['serialized'] and genesis.hash == expected['block_hash']
    assert first.hashPrevBlock == genesis.sha256 and first.nTime == genesis.nTime + 300
    assert first.nBits == genesis.nBits == 0x1f0fffff
    transaction, = first.vtx
    assert len(transaction.vin) == 1 and transaction.vin[0].prevout.n == 0xffffffff
    assert transaction.vin[0].prevout.hash == 0 and transaction.vout[0].scriptPubKey == b'\x6a'
    assert sum(out.nValue for out in transaction.vout) == transaction.vout[0].nValue == 2500000000
    return genesis.hash, first.hash, first.serialize()


def trial():
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)/'cold-test-34930100'
        base.mkdir()
        path = base/'quicknet.proof'
        chain = base/'offline-v1'
        trace = Path(tmp)/'trace'

        def run(expect, *args):
            start = time.monotonic()
            cmd = ['strace', '-f', '-qq', '-e', 'trace=network', '-o', str(trace), str(daemon),
                   '-datadir='+tmp, *args]
            result = subprocess.run(cmd, capture_output=True, timeout=30)
            assert not trace.read_text().strip(), trace.read_text()[:240]
            if isinstance(expect, bytes):
                assert result.returncode == 1 and expect in result.stderr, result.stderr[-300:]
                return
            if result.returncode != 0:
                raise RuntimeError(result.stdout[-700:], result.stderr[-350:])
            debug = (chain/'debug.log').read_text()
            assert 'Shutdown: done' in debug
            assert not (chain/'.cookie').exists() and not list(chain.rglob('wallet.dat'))
            parsed = inspect(chain/'blocks/blk00000.dat')
            assert f'{expect} {parsed[0]} {parsed[1]}' in result.stdout.decode()
            print('PASS', expect, 'elapsed', round(time.monotonic()-start, 4), 'seconds', flush=True)
            return parsed

        run(b'Missing regular')
        path.write_bytes(proof[:-1])
        run(b'proof length')
        path.write_bytes(proof[:15]+b'x'+proof[16:])
        run(b'profile or round')
        path.write_bytes(proof[:64]+bytes(32))
        run(b'randomness')
        corrupt = bytes([proof[16] ^ 1])+proof[17:64]
        path.write_bytes(proof[:16]+corrupt+sha256(corrupt).digest())
        run(b'signature')
        path.write_bytes(proof)
        for option in ('-server=1', '-listen=1', '-regtest', '-testnet', '-conf=other'):
            run(b'Usage', option)
        assert not chain.exists()
        (base/'meglabit.conf').write_text('listen=1\nserver=1\ninvalid-option=1\n')
        first = run('COLD_ACCEPT')
        path.unlink()
        run(b'Missing regular')
        path.write_bytes(proof)
        assert run('COLD_REOPEN') == first
        assert not (Path(tmp)/'ceremony-34930100').exists()
        return first


a, b = trial(), trial()
assert a == b
print('PASS identical offline first blocks, 22 negative checks and no network syscalls')
print(json.dumps(dict(genesis=a[0], first=a[1], bytes=len(a[2]), reward_atomic='2500000000',
                      unspendable=True, historical=True, hardware=False)))
