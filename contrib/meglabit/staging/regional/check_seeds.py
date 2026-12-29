"""Compare three fresh private chain views, each with just one existing seed route."""
import json
import os
import subprocess
import sys
import time

from agreement import REGIONS, capture, compare, require
from seed_probe import ANCHOR, node


def single(region):
    start = time.monotonic()
    with node(region) as (process, rpc, target):
        while time.monotonic()-start < 45:
            require(process.poll() is None)
            try:
                peers = rpc('getpeerinfo')
                if len(peers) == 1:
                    peer = peers[0]
                    require(peer['addr'] == target and not peer['inbound'])
                    height = rpc('getblockcount')
                    if (height >= 107 and height >= peer['startingheight'] and
                            height == peer['synced_headers'] and not peer['inflight']):
                        break
            except subprocess.CalledProcessError:
                pass
            time.sleep(.2)
        else:
            raise TimeoutError('seed view did not synchronize')
        seconds = round(time.monotonic()-start, 3)
        sample = capture(rpc)
        require(sample['chain'][107] == ANCHOR)
        peer, = rpc('getpeerinfo')
        require(peer['addr'] == target and not peer['inbound'] and not peer['inflight'])
        require(peer['synced_headers'] == len(sample['chain'])-1)
        require(rpc('getbestblockhash') == sample['chain'][-1])
        return sample, seconds


def check():
    require(os.geteuid() != 0)
    samples, timings = {}, {}
    for region in REGIONS:
        try:
            samples[region], timings[region] = single(region)
        except (OSError, subprocess.SubprocessError, TimeoutError, ValueError, KeyError, TypeError):
            samples[region] = None
    report = compare(samples, int(time.time()))
    report.update(source='fresh single-peer clients', seconds_to_sync=timings)
    return report


if __name__ == '__main__':
    if not __debug__ or len(sys.argv) != 1:
        sys.exit('Usage: python3 -B check_seeds.py')
    result = check()
    print(json.dumps(result, sort_keys=True, indent=2))
    sys.exit(0 if result['agreed'] else 1)
