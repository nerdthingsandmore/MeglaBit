"""Serve the mainnet explorer over loopback from a local read-only snapshot."""
import argparse
import json
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from history import MAINNET, Observation
from portal import Portal


def observation_file(path):
    with path.open('rb') as stream:
        content = stream.read(4097)
    if len(content)>4096:
        raise ValueError('Observation exceeds limit')
    value = json.loads(content)
    if (type(value) is not dict or set(value)!={'genesis','height','tip','observed'} or
            value['genesis']!=MAINNET.genesis or type(value['height']) is not int or
            value['height']<0 or type(value['observed']) is not int or
            not isinstance(value['tip'],str) or not re.fullmatch('[0-9a-f]{64}',value['tip'])):
        raise ValueError('Invalid mainnet observation')
    return Observation(value['genesis'],value['height'],value['tip'],value['observed'],frozenset())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--index',type=Path,required=True)
    parser.add_argument('--observation',type=Path,required=True)
    parser.add_argument('--port',type=int,default=17480)
    args = parser.parse_args()
    if not 1024<=args.port<=65535:
        parser.error('Use a loopback port between 1024 and 65535')
    with Portal(args.index,lambda:observation_file(args.observation),port=args.port,network=MAINNET) as server:
        print(f'MeglaBit mainnet explorer preflight on http://127.0.0.1:{server.server_port}',flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__=='__main__':
    main()
