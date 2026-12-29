"""One-shot comparison of small private regtest chains. Never changes peer or node state."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

GENESIS = '7a6e4d7e0a7c97071c2ca945dc5a9be1e8f476171eabdd819b2af84ba1636c39'
REGIONS = ('nj', 'eu', 'sg')
MAX_HEIGHT = 1000
MAX_AGE = 120


def digest(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) is not None


def require(condition):
    if not condition:
        raise ValueError('Invalid or inconsistent regtest sample')


def capture(rpc):
    """Read fixed methods, with a second tip check to reject races."""
    first = rpc('getblockchaininfo')
    height = first['blocks']
    tip = first['bestblockhash']
    require(first['chain'] == 'regtest' and type(height) is int and 0 <= height <= MAX_HEIGHT)
    require(digest(tip) and rpc('getblockhash', 0) == GENESIS)
    hashes = [GENESIS] + [rpc('getblockhash', i) for i in range(1, height+1)]
    head = rpc('getblockheader', tip)
    require(head['height'] == height and head['hash'] == hashes[-1] == tip)
    require(head['chainwork'] == first['chainwork'])
    coins = rpc('gettxoutsetinfo')
    require(coins['height'] == height and coins['bestblock'] == tip)
    final = rpc('getfinalizedblockhash')
    require(final == '' or digest(final))
    final_height = hashes.index(final) if final else None
    tips = rpc('getchaintips')
    require([item['hash'] for item in tips if item['status'] == 'active'] == [tip])
    last = rpc('getblockchaininfo')
    require(all(first[k] == last[k] for k in ('chain', 'blocks', 'headers', 'bestblockhash', 'chainwork')))
    require(final == rpc('getfinalizedblockhash'))
    return dict(observed=int(time.time()), header_time=head['time'], chain=hashes,
                work=first['chainwork'], utxo=coins['hash_serialized_3'], outputs=coins['txouts'],
                headers=first['headers'], finalized=final_height,
                parked=sum(item['status'] == 'parked' for item in tips),
                parked_ahead=sum(item['status'] == 'parked' and item['height'] > height for item in tips))


def checked(s, now):
    path = s['chain']
    require(isinstance(path, list) and 1 <= len(path) <= MAX_HEIGHT+1 and path[0] == GENESIS)
    require(all(digest(v) for v in path) and len(set(path)) == len(path))
    require(all(type(s[k]) is int and s[k] >= 0 for k in (
        'observed', 'header_time', 'outputs', 'headers', 'parked', 'parked_ahead')))
    require(s['parked_ahead'] <= s['parked'])
    require(-5 <= now-s['observed'] <= MAX_AGE and s['headers'] >= len(path)-1)
    require(digest(s['work']) and digest(s['utxo']))
    f = s['finalized']
    require(f is None or (type(f) is int and 0 <= f < len(path)))
    return len(path)-1


def compare(samples, now):
    """Report all concerns. No majority vote, chain changes or automated recovery."""
    if set(samples) != set(REGIONS):
        raise ValueError('Three distinct sample slots required')
    issues, good, summary = set(), {}, {}
    for role in REGIONS:
        s = samples[role]
        try:
            height = checked(s, now)
        except (ValueError, TypeError, KeyError, IndexError):
            issues.add('unavailable')
            summary[role] = None
            continue
        good[role] = s
        summary[role] = {k: s[k] for k in ('observed', 'header_time', 'work', 'utxo', 'outputs',
                                         'headers', 'finalized', 'parked', 'parked_ahead')}
        summary[role].update(height=height, tip=s['chain'][-1])
        if s['headers'] > height:
            issues.add('headers-ahead')
        if s['parked_ahead']:
            issues.add('parked-branch')
        # Fixed 207fffff regtest difficulty. Never apply this to ASERT chains.
        if int(s['work'], 16) != 2*(height+1):
            issues.add('unexpected-work')
    common = None
    if len(good) >= 2:
        chains = [s['chain'] for s in good.values()]
        common = -1
        for level in zip(*chains):
            if len(set(level)) != 1:
                break
            common += 1
        for i, a in enumerate(good.values()):
            for b in list(good.values())[i+1:]:
                x, y = a['chain'], b['chain']
                shared = min(len(x), len(y))
                if x[:shared] != y[:shared]:
                    issues.add('equal-work-fork' if a['work'] == b['work'] else 'unequal-work-fork')
                    for source, peer in ((a, y), (b, x)):
                        f = source['finalized']
                        if f is not None and f < shared and source['chain'][f] != peer[f]:
                            issues.add('finalized-conflict')
                elif len(x) != len(y):
                    issues.add('behind')
                elif (a['utxo'], a['outputs']) != (b['utxo'], b['outputs']):
                    issues.add('utxo-disagreement')
    return dict(network='meglabitreg', observed=now, complete=len(good)==len(REGIONS),
                agreed=not issues, common_height=common, issues=sorted(issues), nodes=summary)


def local():
    """Run the installed read-only CLI for the service currently running."""
    require(os.geteuid() == 0)

    def command(*args):
        return subprocess.check_output(args, text=True, timeout=12, stderr=subprocess.DEVNULL).strip()

    def pid():
        return int(command('systemctl', 'show', 'megb-regional.service', '-p', 'MainPID', '--value'))

    current = pid()
    require(current > 1)
    daemon = (Path('/proc')/str(current)/'exe').resolve(strict=True)
    folder = daemon.parent
    require(daemon.name == 'meglabitd' and (folder == Path('/opt/meglabit/regional')
            or folder.parent == Path('/opt/meglabit/versions')))
    cli = folder/'meglabit-cli'
    require(cli.is_file() and cli.resolve(strict=True) == cli)
    for entry in (cli, *cli.parents):
        stat = entry.stat()
        require(stat.st_uid == 0 and not stat.st_mode & 0o022)

    def rpc(method, *params):
        require(method in {'getblockchaininfo', 'getblockhash', 'getblockheader',
                           'gettxoutsetinfo', 'getchaintips', 'getfinalizedblockhash'})
        value = command(cli, '-regtest', '-datadir=/var/lib/megb-regional',
                        '-rpcclienttimeout=6', method, *map(str, params))
        return value if method in {'getblockhash', 'getfinalizedblockhash'} else json.loads(value)

    data = capture(rpc)
    require(current == pid())
    return data


def collect(manager):
    require(os.geteuid() != 0)
    manager = Path(manager).resolve(strict=True)
    st = manager.stat()
    require(manager.is_file() and st.st_uid in (0, os.getuid()) and not st.st_mode & 0o022)
    # Same pinned operator channel as the staging compatibility collector.
    code = Path(__file__).read_text()
    samples = {}
    for role in REGIONS:
        args = ['sudo', '-n', 'python3', '-IB', '-'] if role == 'nj' else [manager, role]
        try:
            data = subprocess.check_output(args, input=code, text=True, timeout=35, stderr=subprocess.DEVNULL)
            require(len(data) < 100000)
            samples[role] = json.loads(data)
        except (OSError, subprocess.SubprocessError, ValueError):
            samples[role] = None
    report = compare(samples, int(time.time()))
    report['source'] = 'service RPC'
    return report


if __name__ == '__main__':
    if sys.argv == ['-']:
        print(json.dumps(local()))
    elif len(sys.argv) == 2:
        report = collect(sys.argv[1])
        print(json.dumps(report, sort_keys=True, indent=2))
        sys.exit(0 if report['agreed'] else 1)
    else:
        sys.exit('Usage: python3 -IB agreement.py path-to-existing-staging-manager')
