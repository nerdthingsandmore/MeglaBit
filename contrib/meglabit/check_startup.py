"""Launch the native offline rehearsal binary on a disposable Linux datadir."""
import argparse
import hashlib
import json
import os
import signal
import subprocess
import tempfile
import time
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('daemon', type=Path, help='path to the offline rehearsal executable')
parser.add_argument('record', type=Path, nargs='?', help='historical round 34930100 JSON for V2')
args = parser.parse_args()
if not args.daemon.is_file() or not os.access(args.daemon, os.X_OK):
    parser.error('the offline rehearsal executable is missing or cannot be run')
if args.record is not None and not args.record.is_file():
    parser.error('the V2 proof record is missing')
daemon = args.daemon.resolve(strict=True)
fixtures = Path(__file__).resolve().parents[2] / 'test/fixtures/meglabit/quicknet'
v2 = args.record is not None
if v2:
    from beacon import load, verify
    from rehearse import search
    record = load(args.record)
    randomness = verify(load(fixtures / 'api.drand.sh-info.json'), record,
                        expected_round=34930100)
    expected = search(bytes.fromhex(randomness), 256, 256, version=2)
    print(json.dumps(expected))
else:
    record = json.loads((fixtures / 'api.drand.sh-30000000.json').read_text())
    expected = json.loads((fixtures / 'rehearsal.json').read_text())
proof = ((b'MBQR0002' if v2 else b'MBQR0001') + record['round'].to_bytes(8, 'big')
         + bytes.fromhex(record['signature'] + record['randomness']))


def fail(reason, *args):
    result = subprocess.run([*cmd, *args], capture_output=True, timeout=10)
    if result.returncode != 1 or reason.encode() not in result.stderr:
        raise RuntimeError((result.returncode, result.stderr))
    print('Rejected', reason)


def start():
    with tempfile.TemporaryFile() as log:
        started = time.monotonic()
        process = subprocess.Popen(cmd, stdout=log, stderr=log)
        try:
            for _ in range(200):
                if process.poll() is not None:
                    log.seek(0)
                    raise RuntimeError(log.read()[-1000:])
                if debug.exists() and 'Done loading' in debug.read_text():
                    break
                time.sleep(0.05)
            else:
                raise RuntimeError('startup timeout')
            print('Ready seconds', round(time.monotonic() - started, 4))
            process.send_signal(signal.SIGTERM)
            if process.wait(timeout=15) != 0:
                raise RuntimeError('shutdown failed')
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
    disk = (base / 'offline-v1/blocks/blk00000.dat').read_bytes()
    raw = bytes.fromhex(expected['serialized'])
    if (disk[:4] != b'MBR1' or int.from_bytes(disk[4:8], 'little') != len(raw)
            or disk[8:8+len(raw)] != raw):
        raise RuntimeError('genesis mismatch')
    if 'Shutdown: done' not in debug.read_text():
        raise RuntimeError('missing shutdown marker')
    print('Verified serialized genesis and shutdown', expected['block_hash'])
    debug.unlink()


with tempfile.TemporaryDirectory() as temp:
    base = Path(temp)
    cmd = [str(daemon), f'-datadir={base}']
    if v2:
        base = base / 'ceremony-34930100'
        base.mkdir()
    path = base / 'quicknet.proof'
    debug = base / 'offline-v1/debug.log'
    fail('Missing regular')
    path.symlink_to(fixtures / 'rehearsal.json')
    fail('Missing regular')
    path.unlink()
    flipped = bytes([proof[16] ^ 32]) + proof[17:64]
    for data, reason in [
            (proof[:-1], 'proof length'), (proof+b'x', 'proof length'),
            (b'X'+proof[1:], 'profile or round'),
            (proof[:15]+b'X'+proof[16:], 'profile or round'),
            (proof[:64]+bytes(32), 'randomness'),
            (proof[:16]+flipped+hashlib.sha256(flipped).digest(), 'signature')]:
        path.write_bytes(data)
        fail(reason)
    if (base / 'offline-v1').exists():
        raise RuntimeError('chain directory created before verification')
    path.write_bytes(proof)
    for flag in ('-listen=1', '-server=1', '-testnet', '-regtest', '-conf=other'):
        fail('Usage', flag)
    (base / 'meglabit.conf').write_text('listen=1\nserver=1\ninvalid-option=1\n')
    start()
    path.unlink()
    fail('Missing regular')
    path.write_bytes(proof)
    start()
    if (base / 'regtest').exists():
        raise RuntimeError('ordinary regtest directory touched')
