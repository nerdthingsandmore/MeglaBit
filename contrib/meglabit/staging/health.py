"""Read-only local seed health. Run as service user in the private namespace."""
import argparse
import json
import shutil
import subprocess
import time
from pathlib import Path


def inspect(cli, directory):
    def rpc(*args):
        return subprocess.check_output([str(cli), '-regtest', '-datadir='+str(directory),
                                        '-rpcclienttimeout=5', *args], text=True, timeout=10).strip()
    genesis = rpc('getblockhash', '0')
    if genesis != '7a6e4d7e0a7c97071c2ca945dc5a9be1e8f476171eabdd819b2af84ba1636c39':
        raise RuntimeError('Unexpected staging genesis')
    info = json.loads(rpc('getblockchaininfo'))
    if info['chain'] != 'regtest':
        raise RuntimeError('Wrong profile')
    header = json.loads(rpc('getblockheader', info['bestblockhash']))
    now = int(time.time())
    free = shutil.disk_usage(directory).free
    peers = len(json.loads(rpc('getpeerinfo')))
    result = dict(observed_utc_epoch=now, header_time=header['time'], free_bytes=free,
                  height=info['blocks'], tip=info['bestblockhash'], work=info['chainwork'],
                  peers=peers, genesis=genesis, profile='isolated-regtest')
    if peers or free < 1024**3 or info['headers'] != info['blocks']:
        raise RuntimeError('Unexpected staging state '+json.dumps(result))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('cli', type=Path)
    parser.add_argument('datadir', type=Path)
    args = parser.parse_args()
    print(json.dumps(inspect(args.cli, args.datadir), indent=2))
