#!/usr/bin/env python3
"""Read a disposable local regtest through the built MeglaBit CLI. Python 3.12+."""
import argparse
import json
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cli', required=True, type=Path)
    parser.add_argument('--datadir', required=True, type=Path)
    parser.add_argument('--rpcport', type=int, default=18499)
    args = parser.parse_args()
    if not 1 <= args.rpcport <= 65535:
        parser.error('--rpcport must be between 1 and 65535')
    cli = args.cli.resolve(strict=True)
    data = args.datadir.resolve(strict=True)
    if not cli.is_file() or not data.is_dir():
        raise ValueError('Expected a CLI file and an existing disposable data directory')
    command = [str(cli), '-regtest', '-datadir='+str(data),
               '-rpcconnect=127.0.0.1', '-rpcport='+str(args.rpcport),
               '-rpcclienttimeout=10', 'getblockchaininfo']
    # No shell, credentials, third-party service or wallet file parsing.
    # The established CLI handles local cookie authentication and RPC errors.
    result = subprocess.run(command, capture_output=True, text=True, timeout=15)
    if result.returncode:
        raise RuntimeError('Local CLI call failed; check that the demo node is running')
    info = json.loads(result.stdout)
    if info.get('chain') != 'regtest':
        raise ValueError('Expected the disposable regtest chain')
    print(json.dumps({'network': info['chain'], 'height': info['blocks'],
                      'best_block': info['bestblockhash'],
                      'public_network_tested': False}, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, RuntimeError,
            subprocess.TimeoutExpired):
        print('Example failed. Check the local node, CLI path, data directory and port. '
              'Keep diagnostic logs private.', file=sys.stderr)
        sys.exit(1)
