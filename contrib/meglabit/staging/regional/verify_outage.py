"""Check a saved pair of private route withdrawals. No live system access."""
import json
from pathlib import Path
import re
import sys

NAMES = {'eu': 'europe', 'sg': 'singapore'}
GENESIS = '7a6e4d7e0a7c97071c2ca945dc5a9be1e8f476171eabdd819b2af84ba1636c39'


def verify(folder):
    def load(stage):
        return json.loads((folder/(stage+'.json')).read_text())

    complete = load('complete')
    cut, remote = complete['region'], complete['other']
    assert {cut, remote} == set(NAMES) and complete['survivor_continuous'] is True
    before, after = load('before'), load('after')
    first, last = before['nj']['network'], after['nj']['network']
    assert first['genesis'] == last['genesis'] == GENESIS
    assert first['height'] >= 107 and first['next_height'] == last['height'] == first['height']+1
    assert last['next_height'] == last['height']+1 and last['outputs'] == first['outputs']+1
    assert load('new-block')['tip'] == last['tip']
    assert int(last['work'], 16) > int(first['work'], 16)
    for k in ('tip', 'utxo'):
        assert all(re.fullmatch('[0-9a-f]{64}', view[k]) for view in (first, last))
        assert first[k] != last[k]
    for k in ('bits', 'reward', 'target', 'relay_fee', 'payment_fee'):
        assert first[k] == last[k]
    for stage in ('before', 'survivors', 'advanced', 'after', 'final'):
        samples = load(stage)
        isolated = stage in ('survivors', 'advanced')
        expected = first if stage in ('before', 'survivors') else last
        assert set(samples) == ({'nj', remote} if isolated else {'nj', 'eu', 'sg'})
        for region, sample in samples.items():
            assert sample['network'] == expected and sample['restarts'] == 0
            assert sample['peers'] == (3-int(isolated) if region == 'nj' else 1)
            for k in ('pid', 'unit', 'source', 'daemon', 'cli', 'protocol'):
                assert sample[k] == before[region][k]
            for k in ('source', 'daemon', 'cli', 'protocol'):
                assert sample[k] == before['nj'][k]
    for stage in ('isolated-start', 'isolated-end', 'isolated-final'):
        assert load(stage) == dict(height=first['height'], tip=first['tip'], peers=0,
                                   pid=before[cut]['pid'])
    for stage, seed, chain in [('via-remote', remote, first), ('via-hub', 'nj', last),
                               ('via-restored', cut, last)]:
        probe = load(stage)
        assert probe['peers'] == 1 and probe['seed'] == seed
        assert all(probe[k] == chain[k] for k in ('tip', 'height', 'utxo'))
        assert 0 < probe['seconds'] <= 45
    assert load('via-remote')['generated'] == last['tip']
    order = ['healthy', 'detected', 'new-block', 'during', 'cleared', 'complete']
    times = [load(key)['time'] for key in order]
    assert times == sorted(times)
    alerts = ['inactive-megb-'+cut+'.socket', 'missing-'+NAMES[cut]]
    for stage in ('healthy', 'detected', 'during', 'cleared'):
        entry = load(stage)
        down = stage in ('detected', 'during')
        assert entry['active'] == (alerts if down else [])
        assert entry['links'] == ([NAMES[remote]] if down else sorted(NAMES.values()))
        network = first if stage in ('healthy', 'detected') else last
        assert entry['tip'] == network['tip'] and entry['height'] == network['height']
    rec = load('recovery')
    assert rec['tip'] == last['tip']
    assert 0 < rec['handshake_seconds'] <= rec['caught_up_seconds'] < 180
    return cut, before, after, rec['caught_up_seconds']


def pair(a, b):
    region, _, middle, seconds = verify(a)
    other, baseline, final, recovered = verify(b)
    assert region != other and middle == baseline
    print('PASS both regions, unchanged processes, isolated peers, relay, alerts and single-seed sync')
    print(region, seconds, 'seconds,', other, recovered, 'seconds. Final height', final['nj']['network']['height'])


if __name__ == '__main__':
    if not __debug__ or len(sys.argv) != 3:
        raise SystemExit('Run python3 -IB verify_outage.py FIRST_DIRECTORY SECOND_DIRECTORY')
    pair(Path(sys.argv[1]), Path(sys.argv[2]))
