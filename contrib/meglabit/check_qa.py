"""Repeatable local MeglaBit checks. Optional node tests require a loopback-only namespace."""
import argparse
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
QA = ROOT/'contrib/meglabit'
UNIT = ('test_first_block_wait', 'staging/test_bootstrap_record', 'staging/test_history',
        'staging/test_revision', 'staging/regional/test_agreement',
        'staging/regional/test_monitor_history', 'staging/regional/test_watch',
        'staging/test_runtime_patches', 'public-testing/test_libevent', 'public-testing/test_blst')
RPC = ('regtest', 'wallet_formats', 'wallet_history', 'recovery', 'forkchoice', 'template',
       'gateway', 'submission', 'settlement', 'explorer', 'reward_fees', 'sustained')
CLI = ('regtest', 'wallet_formats', 'submission', 'reward_fees', 'sustained')


def run(script, *args):
    # Keep raw test output local to the caller. A skipped suite also exits nonzero.
    cmd = [sys.executable, '-EBs', str(script), *args]
    result = subprocess.run(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, timeout=420)
    if result.returncode:
        print(result.stdout, end='', file=sys.stderr)
        sys.exit(f'{script.name} exited with {result.returncode}')
    return result.stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path, help='also run private RPC and CLI tests with this build')
    args = parser.parse_args()
    if not __debug__ or os.geteuid() == 0:
        parser.error('use an unprivileged account with assertions enabled')
    os.umask(0o077)
    if args.build:
        if socket.if_nameindex() != [(1, 'lo')]:
            parser.error('run node tests in an isolated loopback network')
        build = args.build.resolve()
        config = build/'test/config.ini'
        if not config.is_file() or not all(os.access(build/'src'/f, os.X_OK)
                                           for f in ('meglabitd', 'meglabit-cli')):
            parser.error('expected a configured wallet-enabled Linux build with daemon and CLI')
        os.environ.update(BITCOIND=str(build/'src/meglabitd'), BITCOINCLI=str(build/'src/meglabit-cli'))
    tests = 0
    for name in UNIT:
        output = run(QA/(name+'.py'), '-v')
        match = re.search(r'^Ran (\d+) tests? in .*$', output, re.MULTILINE)
        if not match or not int(match[1]) or not output.strip().endswith('OK'):
            sys.exit(f'{name} did not pass in full')
        tests += int(match[1])
        print('PASS', name, match[1], flush=True)
    print('PASS unit tests', tests, flush=True)
    if not args.build:
        return
    with TemporaryDirectory() as scratch:
        for mode, names in (('rpc', RPC), ('cli', CLI)):
            for name in names:
                extra = ['--usecli'] if mode == 'cli' else []
                output = run(ROOT/'test/functional'/f'feature_meglabit_{name}.py',
                             '--configfile='+str(config), f'--tmpdir={scratch}/{mode}-{name}', *extra)
                if 'Tests successful' not in output:
                    sys.exit(f'{name} did not finish')
                if name == 'settlement':
                    report = Path(scratch)/'settlement.json'
                    line, = [line.split('(INFO): SETTLEMENT ', 1)[1] for line in output.splitlines()
                             if '(INFO): SETTLEMENT ' in line]
                    report.write_text(line+'\n')
                    run(QA/'staging/test_settlement.py', str(report))
                print('PASS', mode, name, flush=True)
    print('PASS functional runs', len(RPC)+len(CLI))


if __name__ == '__main__':
    main()
