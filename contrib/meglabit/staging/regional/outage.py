"""From the private New Jersey hub, withdraw one leaf route, then restore it."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import time

import seed_probe

HERE = Path(__file__).resolve().parent
NAMES = {'eu': 'europe', 'sg': 'singapore'}
CLI = ['/opt/meglabit/regional/meglabit-cli', '-regtest', '-datadir=/var/lib/megb-regional',
       '-rpcclienttimeout=5']
EXPECTED = '18e31b66aeffb58a2c12c124d841e61ba511ff4f'
REGIONS = ('nj', 'eu', 'sg')


def run(*args, data=None, timeout=25):
    return subprocess.check_output(args, input=data, text=True, timeout=timeout).strip()


def control(*args):
    return run('sudo', '-n', 'systemctl', *args)


def hub(*args):
    return run('sudo', '-n', *CLI, *args)


def wait(check, seconds=40):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return
        time.sleep(.35)
    raise TimeoutError('Regional check deadline exceeded')


def peers():
    return {p['addr']: p for p in json.loads(hub('getpeerinfo')) if not p['inbound']}


def route(region):
    return '127.0.0.1:'+str(seed_probe.PORTS[region])


def established(region):
    link = peers().get(route(region))
    return bool(link and link['version'] == 70016 and link['lastrecv'])


def assert_down(region):
    assert route(region) not in peers()
    with socket.socket() as sock:
        sock.settimeout(1)
        assert sock.connect_ex(('127.0.0.1', seed_probe.PORTS[region])) != 0
    assert control('show', f'megb-{region}.socket', '-p', 'ActiveState', '--value') == 'inactive'


def watch(alerts):
    before = int(time.time())
    result = subprocess.run(['sudo', '-n', 'systemctl', 'start', 'megb-watch.service'],
                            capture_output=True, timeout=25)
    sample = json.loads(run('sudo', '-n', 'cat', '/var/lib/megb-watch/health.json'))
    assert sample['time'] >= before - 1
    assert sorted(alerts) == sample['active'] and not sample['pending'], sample['active']
    assert (result.returncode != 0) == bool(alerts)
    assert sample['page']['tip'] == sample['node']['tip']
    return dict(time=sample['time'], active=sample['active'], links=sorted(sample['links']),
                height=sample['node']['height'], tip=sample['page']['tip'])


def same_process(previous, current):
    for key in ('source', 'daemon', 'cli', 'unit', 'pid', 'restarts', 'protocol'):
        assert previous[key] == current[key], key


class Exercise:
    def __init__(self, region, manager, directory):
        self.region = region
        self.other, = set(NAMES) - {region}
        self.manager = manager.resolve(strict=True)
        self.folder = directory
        self.folder.mkdir(mode=0o700)
        self.unit = 'megb-'+region+'.socket'
        self.timer = 'megb-recover-'+region+'-'+str(os.getpid())
        self.started = time.monotonic()
        self.alerts = ['inactive-'+self.unit, 'missing-'+NAMES[region]]

    def record(self, name, payload):
        with (self.folder/(name+'.json')).open('x') as out:
            json.dump(payload, out, indent=2, sort_keys=True)
            out.write('\n')
        print(f'{time.monotonic()-self.started:.2f}s', name, flush=True)
        return payload

    def snapshot(self, region):
        code = (HERE/'rollout_status.py').read_text()
        args = ['sudo', '-n', 'python3', '-IB', '-'] if region == 'nj' else [self.manager, region]
        snap = json.loads(run(*args, data=code))
        assert snap['source'] == EXPECTED and snap['restarts'] == 0
        return snap

    def capture(self, name, outage=False):
        snap = {}
        for region in REGIONS:
            if outage and region == self.region:
                continue
            entry = self.snapshot(region)
            snap[region] = entry
            assert entry['network'] == snap['nj']['network']
            assert entry['peers'] == (3-int(outage) if region == 'nj' else 1)
            if name != 'before':
                same_process(self.base[region], entry)
        return self.record(name, snap)

    def isolated(self, name):
        # The management path stays up. No template is possible with zero peers.
        assert_down(self.region)
        code = (HERE/'rollout_status.py').read_text().split("if __name__ ==")[0]
        code += f"""
assert __debug__
args = {CLI!r}
assert prop('ActiveState') == 'active'
pid = int(prop('MainPID'))
assert Path('/proc', str(pid), 'exe').resolve(strict=True) == Path('/opt/meglabit/regional/meglabitd')
info = json.loads(command(*args, 'getblockchaininfo'))
net = json.loads(command(*args, 'getnetworkinfo'))
assert info['chain'] == 'regtest' and net['networkactive'] and not net['connections']
assert info['blocks'] == info['headers']
assert command(*args, 'getblockhash', '0') == '{seed_probe.GENESIS}'
print(json.dumps(dict(height=info['blocks'], tip=info['bestblockhash'], pid=pid, peers=net['connections'])))
"""
        result = self.record(name, json.loads(run(self.manager, self.region, data=code)))
        ref = self.base[self.region]
        assert result['pid'] == ref['pid'] and result['tip'] == ref['network']['tip']
        assert result['height'] == ref['network']['height']

    def isolate(self):
        # Only stop the named listener. Explicitly retire its existing hub peer.
        control('stop', self.unit)
        if route(self.region) in peers():
            hub('disconnectnode', route(self.region))
        wait(lambda: route(self.region) not in peers())
        wait(lambda: not run('systemctl', 'list-units', '--state=active', '--no-legend',
                             'megb-'+self.region+'@*.service'))
        self.isolated('isolated-start')
        assert established(self.other)
        self.record('detected', watch(self.alerts))
        self.capture('survivors', outage=True)

    def on_block(self, digest):
        self.record('new-block', dict(tip=digest, time=int(time.time())))
        wait(lambda: hub('getbestblockhash') == digest)
        assert_down(self.region)
        print('Hub received block through surviving remote peer', flush=True)

    def exercise(self):
        network = self.base['nj']['network']
        probe = seed_probe.check(self.other, network, on_block=self.on_block)
        self.record('via-remote', probe)
        assert_down(self.region)
        control('start', 'megb-refresh.service')
        wait(lambda: probe['generated'] in Path('/var/cache/megb-page/index.html').read_text())
        self.isolated('isolated-end')
        current = self.capture('advanced', outage=True)['nj']['network']
        assert current['tip'] == probe['generated'] and current['height'] == network['height']+1
        self.record('via-hub', seed_probe.check('nj', current))
        self.record('during', watch(self.alerts))
        self.isolated('isolated-final')
        assert control('is-active', self.timer+'.timer') == 'active'
        assert peers()[route(self.other)]['id'] == self.other_id

    def recover(self):
        start = time.monotonic()
        control('start', self.unit)
        wait(lambda: established(self.region))
        handshake = time.monotonic()-start
        tip = hub('getbestblockhash')
        code = f"import subprocess; print(subprocess.check_output({CLI!r}+['getbestblockhash'], text=True).strip())"
        wait(lambda: run(self.manager, self.region, data=code) == tip)
        duration = time.monotonic()-start
        control('stop', self.timer+'.timer')
        self.record('recovery', dict(handshake_seconds=round(handshake, 3),
                                     caught_up_seconds=round(duration, 3), tip=tip))
        print('Recovered and synchronized', self.region, 'in', round(duration, 3), 's', flush=True)
        control('start', 'megb-refresh.service')
        self.record('cleared', watch([]))

    def run(self):
        self.record('healthy', watch([]))
        run('bash', HERE/'verify.sh')
        self.base = self.capture('before')
        ref = self.base['nj']['network']
        assert ref['genesis'] == seed_probe.GENESIS and 107 <= ref['height'] < 1000
        assert hub('getblockhash', '107') == seed_probe.ANCHOR
        assert all(established(r) for r in NAMES)
        self.other_id = peers()[route(self.other)]['id']
        self.original_id = peers()[route(self.region)]['id']
        run('sudo', '-n', 'systemd-run', '--unit='+self.timer, '--on-active=3min',
            '--timer-property=AccuracySec=1s', '/usr/bin/systemctl', 'start', self.unit)
        assert control('is-active', self.timer+'.timer') == 'active'
        try:
            self.isolate()
            self.exercise()
        finally:
            self.recover()
        after = self.capture('after')
        assert peers()[route(self.other)]['id'] == self.other_id
        assert peers()[route(self.region)]['id'] != self.original_id
        assert after['nj']['network']['height'] == ref['height'] + 1
        self.record('via-restored', seed_probe.check(self.region, after['nj']['network']))
        print(run('bash', HERE/'verify.sh'), flush=True)
        time.sleep(3)
        self.capture('final')
        self.record('complete', dict(region=self.region, other=self.other, survivor_continuous=True,
                                     time=int(time.time())))
        print('PASS', self.region, 'route withdrawal and recovery', flush=True)


if __name__ == '__main__':
    if not __debug__ or os.geteuid() == 0:
        raise SystemExit('Run with assertions as the staging operator, without sudo')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('region', choices=NAMES)
    parser.add_argument('management', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--advance-one-regtest-block', action='store_true', required=True)
    args = parser.parse_args()
    Exercise(args.region, args.management, args.output).run()
