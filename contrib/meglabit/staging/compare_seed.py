"""Compare separate local compilation trees and their wallet-free private packages."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile

from check_revision import NODES, inspect, read_files, require

ARCHIVE = 'meglabit-regtest-seed.tar.gz'
SETTINGS = (
    'BUILD_BITCOIN_WALLET:BOOL=OFF', 'BUILD_BITCOIN_QT:BOOL=OFF',
    'BUILD_BITCOIN_ZMQ:BOOL=OFF', 'ENABLE_UPNP:BOOL=OFF', 'ENABLE_NATPMP:BOOL=OFF',
    'ENABLE_HARDENING:BOOL=ON', 'CMAKE_BUILD_TYPE:STRING=Release',
    'CMAKE_CXX_FLAGS_RELEASE:STRING=-O1', 'CMAKE_GENERATOR:INTERNAL=Ninja',
)


def git(tree, *args):
    return subprocess.check_output(['git', '-C', tree/'source', *args], text=True).strip()


def measure(tree, revision):
    require(git(tree, 'rev-parse', 'HEAD') == revision and
            (tree/'SOURCE').read_text() == revision+'\n', 'different source revision')
    require(not git(tree, 'status', '--porcelain'), 'source changed')
    epoch = git(tree, 'log', '-1', '--format=%ct')
    require((tree/'EPOCH').read_text() == epoch+'\n', 'timestamp mismatch')
    cache = set((tree/'build/CMakeCache.txt').read_text().splitlines())
    require(set(SETTINGS) <= cache, 'wrong seed configuration')
    require('CMAKE_HOME_DIRECTORY:INTERNAL='+str(tree/'source') in cache, 'source path mismatch')
    archive = tree/'package'/ARCHIVE
    record = inspect(archive, revision)
    require(record['package'] == 'meglabit-regtest-seed', 'wrong package')
    require((tree/'package/SHA256SUMS').read_text() == record['sha256']+'  '+ARCHIVE+'\n',
            'package checksum mismatch')
    _, files = read_files(archive.read_bytes())
    executables = {}
    for name in NODES:
        path = tree/'build/src'/name
        data = path.read_bytes()
        require(str(tree).encode() not in data, 'local build path retained')
        # Recreate the packaging transformation, checking that the packaged
        # pair really comes from the unstripped files under comparison.
        with tempfile.TemporaryDirectory() as work:
            stripped = Path(work)/name
            subprocess.run(['strip', '--strip-debug', '-o', stripped, path], check=True)
            require(stripped.read_bytes() == files[name], 'package and build differ')
        executables[name] = dict(sha256=sha256(data).hexdigest(), bytes=len(data),
                                 packaged_sha256=sha256(files[name]).hexdigest())
    sums = ''.join(executables[name]['sha256']+'  build/src/'+name+'\n' for name in NODES)
    require((tree/'binaries.sha256').read_text() == sums, 'binary checksum mismatch')
    return dict(epoch=int(epoch), archive=record, programs=executables)


def compare(left, right, revision):
    require(left != right, 'two separate builds required')
    for relative in ['source/.git/HEAD', 'build/.ninja_log', 'build/CMakeCache.txt',
                     'build/src/CMakeFiles/util.dir/clientversion.cpp.o', 'package/'+ARCHIVE,
                     *('build/src/'+name for name in NODES)]:
        a, b = left/relative, right/relative
        require(not a.samefile(b), 'shared build input or output')
    a, b = measure(left, revision), measure(right, revision)
    for relative in ['package/'+ARCHIVE, *('build/src/'+name for name in NODES)]:
        require((left/relative).read_bytes() == (right/relative).read_bytes(), 'byte mismatch in '+relative)
    require(a == b, 'inconsistent build records')
    return dict(a, network='meglabitreg', signed=False, local_builds=2, independent_review=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('revision')
    parser.add_argument('first', type=Path)
    parser.add_argument('second', type=Path)
    args = parser.parse_args()
    try:
        result = compare(args.first.resolve(), args.second.resolve(), args.revision)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, 'Comparison failed: '+str(exc)+'\n')
    print(json.dumps(result, sort_keys=True, indent=2))
