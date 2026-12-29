"""Bounded delay and failed relay simulation against the pinned V2 exercise."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from beacon import FIXTURES, load, verify
from rehearse import search

ROUND = 34930100
SOURCES = ('api.drand.sh', 'api2.drand.sh', 'api3.drand.sh')
META = load(FIXTURES/'api.drand.sh-info.json')


def collect(read, limit):
    """Reject substitutes. Require matching verified records from two named relays."""
    start = time.monotonic()
    until = start + limit
    accepted = {}
    errors = 0
    while time.monotonic() < until:
        for source in SOURCES:
            if source in accepted:
                continue
            if time.monotonic() >= until:
                break
            try:
                raw = read(source, ROUND)
                if time.monotonic() >= until:
                    break
                verify(META, raw, expected_round=ROUND)
            except (OSError, ValueError):
                errors += 1
                continue
            if time.monotonic() >= until:
                break
            if accepted and next(iter(accepted.values())) != raw:
                raise ValueError('Verified records disagree')
            accepted[source] = raw
            if len(accepted) >= 2:
                return raw, time.monotonic()-start, errors
        time.sleep(min(.05, max(0, until-time.monotonic())))
    raise TimeoutError('HOLD. The required round remains unchanged.')


def run(directory, daemon):
    def replay(source, requested):
        assert requested == ROUND
        return load(directory/(source+'.json'))

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for case in ('outage', 'wrong-round', 'one-source', 'late-response'):
            def fail(source, requested):
                assert requested == ROUND
                if case == 'wrong-round':
                    return dict(replay(source, requested), round=ROUND-1)
                if case == 'one-source' and source == SOURCES[1]:
                    return replay(source, requested)
                if case == 'late-response':
                    time.sleep(.4)
                    return replay(source, requested)
                raise TimeoutError()

            try:
                collect(fail, .35 if case != 'one-source' else 2)
            except TimeoutError as exc:
                assert 'HOLD' in str(exc)
                assert not list(root.iterdir())
                print('PASS hold', case, flush=True)
            else:
                raise RuntimeError('Unexpected proof acceptance')
        start = time.monotonic()

        def delayed(source, requested):
            if source == SOURCES[0] or time.monotonic()-start < 1:
                raise TimeoutError()
            return replay(source, requested)

        record, duration, failures = collect(delayed, 15)
        assert duration >= 1 and failures > 0
        received = time.monotonic()
        randomness = verify(META, record, expected_round=ROUND)
        verified = time.monotonic()
        block = search(bytes.fromhex(randomness), 256, 256, version=2)
        built = time.monotonic()
        assert block['block_hash'] == '00047474bf82579c8d44ba15c5f46da21e7a383b7da1351627047167b6acc1cd'
        print('PASS exact delayed round', ROUND, 'retrieval including checks', round(duration, 4),
              'verification', round(verified-received, 4), 'search', round(built-verified, 4), flush=True)
        path = root/'accepted.json'
        path.write_text(json.dumps(record))
        subprocess.run([sys.executable, '-B', Path(__file__).with_name('check_startup.py'),
                        daemon, path], check=True, timeout=60)


if __name__ == '__main__':
    if not __debug__ or len(sys.argv) != 3:
        sys.exit('Use check_delay.py REPLAY_DIRECTORY NATIVE_DAEMON with assertions enabled')
    run(Path(sys.argv[1]), Path(sys.argv[2]))
