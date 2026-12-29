"""Compare two clean private desktop builds and their packaged executables."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'staging'))
from check_revision import DESKTOP, inspect, read_files, require

ARCHIVE = 'meglabit-qt-regtest-linux-x86_64.tar.gz'
SETTINGS = {
    'BUILD_BITCOIN_WALLET:BOOL=ON', 'BUILD_BITCOIN_QT:BOOL=ON',
    'ENABLE_QRCODE:BOOL=ON', 'ENABLE_HARDENING:BOOL=ON', 'ENABLE_TEST:BOOL=ON',
    'CMAKE_BUILD_TYPE:STRING=Release', 'CMAKE_C_FLAGS_RELEASE:STRING=-O1',
    'CMAKE_CXX_FLAGS_RELEASE:STRING=-O1', 'CMAKE_GENERATOR:INTERNAL=Ninja',
}


def measure(tree, revision):
    source = tree/'source'
    def git(*args):
        return subprocess.check_output(['git', '-C', source, *args], text=True).strip()

    require(git('rev-parse', 'HEAD') == revision and
            (tree/'SOURCE').read_text() == revision+'\n', 'source revision mismatch')
    require(not git('status', '--porcelain'), 'source changed')
    require((tree/'EPOCH').read_text() == git('log', '-1', '--format=%ct')+'\n', 'epoch mismatch')
    build = source/'build/megb-dev'
    cache = set((build/'CMakeCache.txt').read_text().splitlines())
    required = SETTINGS | {
        f'CMAKE_C_FLAGS:STRING=-ffile-prefix-map={tree}=/usr/src/meglabit',
        f'CMAKE_CXX_FLAGS:STRING=-ffile-prefix-map={tree}=/usr/src/meglabit',
        f'CMAKE_HOME_DIRECTORY:INTERNAL={source}',
    }
    require(required <= cache, 'unexpected build settings')
    archive = tree/'package'/ARCHIVE
    record = inspect(archive, revision)
    require(record['package'] == 'meglabit-qt-regtest-linux-x86_64', 'wrong package')
    require((archive.with_name(ARCHIVE+'.sha256')).read_text() ==
            record['sha256']+'  '+ARCHIVE+'\n', 'archive checksum list mismatch')
    _, files = read_files(archive.read_bytes())
    programs = {}
    sums = []
    for name in DESKTOP:
        relative = 'source/build/megb-dev/src/'+('qt/' if name == 'meglabit-qt' else '')+name
        binary = tree/relative
        raw = binary.read_bytes()
        require(str(tree).encode() not in raw, 'build directory retained in '+name)
        require(b'/usr/src/meglabit/source/' in raw, 'stable source path missing from '+name)
        with tempfile.TemporaryDirectory() as temporary:
            stripped = Path(temporary)/name
            subprocess.run(['strip', '--strip-debug', '-o', stripped, binary], check=True)
            require(stripped.read_bytes() == files[name], 'package and compiled program differ')
        digest = sha256(raw).hexdigest()
        sums.append(digest+'  '+relative+'\n')
        programs[name] = dict(sha256=digest, bytes=len(raw), packaged_sha256=sha256(files[name]).hexdigest())
    require((tree/'binaries.sha256').read_text() == ''.join(sums), 'executable checksum list mismatch')
    return dict(archive=record, programs=programs)


def compare(first, second, revision):
    require(first != second, 'two directories required')
    for relative in ('source/.git/HEAD', 'source/build/megb-dev/.ninja_log',
                     'source/build/megb-dev/src/CMakeFiles/util.dir/clientversion.cpp.o',
                     'package/'+ARCHIVE):
        require(not (first/relative).samefile(second/relative), 'shared build output')
    left, right = measure(first, revision), measure(second, revision)
    require(left == right, 'build or archive digests differ')
    require((first/'package'/ARCHIVE).read_bytes() == (second/'package'/ARCHIVE).read_bytes(),
            'archive bytes differ')
    return dict(left, source=revision, local_builds=2, different_directories=True,
                independent_verification=False, signed=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('revision')
    parser.add_argument('first', type=Path)
    parser.add_argument('second', type=Path)
    args = parser.parse_args()
    try:
        result = compare(args.first.resolve(), args.second.resolve(), args.revision)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, 'Comparison failed: '+str(error)+'\n')
    print(json.dumps(result, indent=2, sort_keys=True))
