"""Offline check of a three-region, one-candidate regtest rehearsal."""
import argparse
import hashlib
import json
from pathlib import Path
import re


def build(directory):
    source = (directory/'SOURCE').read_bytes()
    sums = {}
    for line in (directory/'SHA256SUMS').read_text().splitlines():
        digest, name = line.split()
        if not re.fullmatch('[a-f0-9]{64}', digest) or name in sums:
            raise ValueError('Invalid manifest')
        sums[name] = digest
    assert hashlib.sha256(source).hexdigest() == sums['SOURCE']
    revision = source.decode('ascii').strip()
    assert re.fullmatch('[a-f0-9]{40}', revision)
    return revision, sums['meglabitd'], sums['meglabit-cli']


def verify(folder, original, candidate, before, during, after):
    assert original[0] != candidate[0] and original[1] != candidate[1]
    assert len(set([before, *during, *after])) == 1 + len(during) + len(after)
    baseline = {}
    pids = {}
    for stage in [before, *during, *after]:
        for region, peers in [('nj', 3), ('sg', 1), ('eu', 1)]:
            snap = json.loads((folder/f'{stage}-{region}.json').read_text())
            if stage == before:
                baseline[region] = snap
            expected = candidate if region == 'eu' and stage in during else original
            assert (snap['source'], snap['daemon'], snap['cli']) == expected, (stage, region, 'build')
            assert snap['unit'] == baseline[region]['unit'], (stage, region, 'unit')
            assert snap['protocol'] == baseline['nj']['protocol'], (stage, region, 'protocol')
            assert snap['network'] == baseline['nj']['network'], (stage, region, 'chain')
            assert snap['restarts'] == 0 and snap['peers'] == peers, (stage, region, 'health')
            assert snap['pid'] > 1
            if region != 'eu':
                assert snap['pid'] == baseline[region]['pid'], (stage, region, 'restart')
            else:
                phase = 'before' if stage == before else 'trial' if stage in during else 'restored'
                assert snap['pid'] == pids.setdefault(phase, snap['pid']), (stage, 'unstable PID')
        print('Checked', stage, 'at block', snap['network']['height'])
    assert len(set(pids.values())) == 3, 'Missing European restart'
    print('PASS regional binaries, process continuity, peers, chain, payment and template')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Assertions required')
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('snapshots', type=Path)
    args.add_argument('original', type=Path)
    args.add_argument('candidate', type=Path)
    args.add_argument('--before', required=True)
    args.add_argument('--during', nargs='+', required=True)
    args.add_argument('--after', nargs='+', required=True)
    options = args.parse_args()
    verify(options.snapshots, build(options.original), build(options.candidate),
           options.before, options.during, options.after)
