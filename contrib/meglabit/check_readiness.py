"""Check in-process job eligibility on historical, genesis-only cold starts."""
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_replay import PROOF, REFERENCE

PROGRAM = ROOT/'build/megb-dev/src/meglabit-startuptest'
AGES = {'F': 300, 'B': 86400, 'S': 86401, 'W': 300}


def start(folder, case, rejected=None, options=()):
    trace = folder/'network'
    command = ['strace', '-f', '-qq', '-e', 'trace=network', '-o', str(trace),
               str(PROGRAM), '-datadir='+str(folder), *options]
    t = time.monotonic()
    run = subprocess.run(command, input=case.encode(), capture_output=True, timeout=35)
    elapsed = round(time.monotonic()-t, 4)
    assert trace.read_bytes() == b''
    if rejected:
        assert run.returncode != 0 and rejected.encode() in run.stderr, run.stderr[-550:]
        assert b'READY ' not in run.stdout
        return
    if run.returncode:
        raise RuntimeError(run.stdout[-600:], run.stderr[-600:])
    lines = [line for line in run.stdout.decode().splitlines() if line.startswith(('HELD ', 'READY '))]
    line, = lines
    status, label, age, *extra = line.split(maxsplit=3)
    assert label == case and int(age) == AGES[case]
    base = folder/'startup-test-34930100/offline-v1'
    assert 'Shutdown: done' in (base/'debug.log').read_text()
    assert not list(base.rglob('wallet.dat')) and not (base/'.cookie').exists()
    data = bytes.fromhex(REFERENCE['serialized'])
    with (base/'blocks/blk00000.dat').open('rb') as f:
        assert f.read(8) == b'MBR1'+len(data).to_bytes(4,'little') and f.read(len(data)) == data
        while chunk := f.read(65536):
            assert not chunk.strip(b'\0')
    if case in ('S','W'):
        assert status == 'HELD' and not extra
        return None, elapsed
    assert status == 'READY'
    job = json.loads(extra[0])
    assert job['height'] == 1 and job['previousblockhash'] == REFERENCE['block_hash']
    assert job['bits'] == '1a0266e4' and int(job['target'],16) == 0x0266e4 << (8 * (0x1a - 3))
    assert job['coinbasevalue'] == 2500000000 and job['transactions'] == []
    assert job['curtime'] == REFERENCE['timestamp']+AGES[case]
    assert job['mintime'] == REFERENCE['timestamp']+1 and job['sizelimit'] == 32000000
    return job, elapsed


def test():
    timings, records = {}, {}
    for case in AGES:
        with tempfile.TemporaryDirectory(dir='/dev/shm') as tmp:
            directory = Path(tmp)
            base = directory/'startup-test-34930100'
            base.mkdir()
            path = base/'quicknet.proof'
            start(directory, case, 'Missing regular')
            path.write_bytes(PROOF[:-1])
            start(directory, case, 'proof length')
            path.write_bytes(PROOF)
            start(directory, case, 'Usage', ('-server=1',))
            start(directory, 'X', 'Unknown startup test')
            assert not (base/'offline-v1').exists()
            job, seconds = start(directory, case)
            start(directory, case, 'requires a fresh directory')
            records[case] = job
            timings[case] = seconds
            print('PASS',case,AGES[case], 'job' if job else 'held',seconds,flush=True)
    for k in ('height','previousblockhash','bits','target','coinbasevalue','mintime','sizelimit'):
        assert records['F'][k] == records['B'][k]
    print(json.dumps(dict(jobs=records, elapsed=timings, genesis=REFERENCE['block_hash'],
                          program=sha256(PROGRAM.read_bytes()).hexdigest(), negative=20, offline=True,
                          disconnected_denials=8, historical=True, profile='genesis-only'),sort_keys=True))


if __name__ == '__main__':
    if not __debug__ or os.geteuid()==0 or socket.if_nameindex() != [(1,'lo')]:
        sys.exit('Use assertions and an unprivileged loopback-only namespace')
    test()
