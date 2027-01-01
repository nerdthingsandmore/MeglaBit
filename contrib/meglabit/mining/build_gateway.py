"""Build the pinned public-gateway candidate without changing an existing checkout.

Uses only the recorded upstream Git object and the hash-checked public patch.
The result is a candidate, not an approved binary release or running pool.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parent


def run(command, cwd, log, env=None):
    with log.open('ab') as output:
        subprocess.run(command, cwd=cwd, env=env, stdout=output,
                       stderr=subprocess.STDOUT, check=True, timeout=600)


def build(checkout, work, testnet=False):
    if os.geteuid() == 0:
        raise ValueError('Build as an ordinary user')
    if work.exists() or work.is_symlink():
        raise ValueError('Use a new work directory')
    record = json.loads((ROOT/'gateway-source.json').read_text())
    patch = ROOT/'cashstratum-mainnet.patch'
    if sha256(patch.read_bytes()).hexdigest() != record['patch_sha256']:
        raise ValueError('Gateway patch checksum differs')
    patches = [patch]
    if testnet:
        overlay = ROOT/'cashstratum-testnet.patch'
        if sha256(overlay.read_bytes()).hexdigest() != record['testnet_overlay_sha256']:
            raise ValueError('Testnet overlay checksum differs')
        patches.append(overlay)
    revision = record['upstream_commit']
    actual = subprocess.check_output(
        ['git', '-C', str(checkout), 'rev-parse', revision+'^{commit}'], text=True).strip()
    if actual != revision:
        raise ValueError('Pinned upstream object is missing')
    os.umask(0o077)
    work.mkdir(mode=0o700)
    work = work.resolve()
    source = work/'source'
    source.mkdir(mode=0o700)
    archive = work/'upstream.tar'
    with archive.open('xb') as output:
        subprocess.run(['git', '-C', str(checkout), 'archive', revision],
                       stdout=output, check=True, timeout=30)
    # Python 3.12's data filter excludes unsafe paths and special files. Git
    # archive does not include untracked/modified operational files or .git.
    with tarfile.open(archive) as files:
        files.extractall(source, filter='data')
    log = work/'build.log'
    for patch in patches:
        run(['git', 'apply', '--no-index', '--check', str(patch)], source, log)
        run(['git', 'apply', '--no-index', str(patch)], source, log)
    run(['sh', 'autogen.sh'], source, log)
    output = work/'build'
    output.mkdir(mode=0o700)
    env = dict(os.environ)
    flags = ('-O2 -march=x86-64 -mtune=generic -fstack-protector-all '
             '-fPIE -D_FORTIFY_SOURCE=2 -DMEGB_PUBLIC_MAINNET=1')
    env.update(YASM='no', CFLAGS=flags+' -Wall', CXXFLAGS=flags,
               LDFLAGS='-pie -Wl,-z,relro,-z,now,-z,noexecstack')
    run([str(source/'configure'), '--disable-sv2'], output, log, env)
    run(['make', '-j2'], output, log, env)
    run(['make', '-j2', 'check'], output, log, env)
    binary = output/'src/ckpool'
    result = dict(record, candidate_binary_sha256=sha256(binary.read_bytes()).hexdigest(),
                  upstream_archive_sha256=sha256(archive.read_bytes()).hexdigest(),
                  native_tests_passed=True, services_started=False,
                  production_profile_present=False,
                  target_network='meglabittest' if testnet else 'main')
    (work/'RESULT.json').write_text(json.dumps(result, indent=2)+'\n')
    print('PASS pinned gateway build and native checks; services remain stopped.')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-checkout', type=Path, required=True)
    p.add_argument('--work', type=Path, required=True)
    p.add_argument('--testnet', action='store_true', help='build the dedicated testnet gateway')
    a = p.parse_args()
    build(a.source_checkout.resolve(), a.work.absolute(), a.testnet)
