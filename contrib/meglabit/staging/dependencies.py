"""Inventory the private Dec 18 snapshot and retained MinGW source inputs."""
from pathlib import Path
import hashlib
import json
import re
import subprocess
import sys
import tarfile
import zipfile

PIN = 'd038402c739a854ee56c53bc168d3a98b95d1bfb6a493e17a244982c08f869e7'
WINDOWS = '5a5a5d2b7b18d1bebb7fac1d3b198df2ee264539'
RECIPES = {'qtbase': 'qt', 'qttools': 'qt', 'qttranslations': 'qt', 'db': 'bdb',
           'gmp': 'libgmp', 'openssl': 'openssl', 'boost': 'boost', 'libevent': 'libevent',
           'qrencode': 'qrencode', 'zlib': 'zlib'}


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inventory(root, target):
    target.mkdir(mode=0o700, exist_ok=True)
    manifest = (root/'snapshot.json').read_bytes()
    if digest(manifest) != PIN:
        raise ValueError('Wrong snapshot')
    artifacts = json.loads(manifest)['artifacts']
    for entry in artifacts:
        assert digest((root/entry['name']).read_bytes()) == entry['sha256']
    compilers = {name: run(name, '--version').splitlines()[0] for name in
                 ['cmake', 'ninja', 'g++', 'ld', 'x86_64-w64-mingw32-g++',
                  'x86_64-w64-mingw32-ld', 'python3']}
    linux = {}
    with tarfile.open(root/'meglabit-qt-regtest-linux-x86_64.tar.gz') as archive:
        entries = archive.extractfile('meglabit-qt-regtest-linux-x86_64/RUNTIME.txt').read().decode()
        for row in entries.splitlines():
            package, version = row.split()
            installed = run('dpkg-query', '-W', '-f=${Version}', package)
            notice = Path('/usr/share/doc')/package.split(':')[0]/'copyright'
            assert installed == version and notice.is_file(), package
            linux[package] = dict(version=version, notice=str(notice), sha256=digest(notice.read_bytes()))
    win = {}
    with zipfile.ZipFile(root/'meglabit-regtest-win64.zip') as zipped:
        names = {n.split('/notices/', 1)[1]: zipped.read(n) for n in zipped.namelist() if '/notices/' in n}
        imports = {Path(n).stem: zipped.read(n).decode().splitlines() for n in zipped.namelist() if '/imports/' in n}
        assert len(imports) == 3 and len(names) == 16
    for component, recipe in RECIPES.items():
        spec = run('git', 'show', WINDOWS+':depends/packages/'+recipe+'.mk')
        key = component+'_' if component in ('qttools', 'qttranslations') else ''
        pin = re.search(r'^\$\(package\)_'+key+r'sha256_hash=([0-9a-f]{64})$', spec, re.M)[1]
        source, = [f for f in Path('depends/sources').glob(component+'*')
                   if f.is_file() and digest(f.read_bytes()) == pin]
        checked = {}
        with tarfile.open(source, 'r|*') as src:
            for member in src:
                if member.name in names:
                    assert member.isfile()
                    content = src.extractfile(member).read()
                    assert content == names.pop(member.name)
                    checked[member.name] = digest(content)
        assert checked or component in ('qttools', 'qttranslations')
        win[component] = dict(archive=source.name, sha256=pin, recipe=recipe+'.mk', notices=checked)
        print('Matched', source.name, 'notices', len(checked), flush=True)
    assert not names
    vendored = {}
    for f in ['COPYING', 'src/leveldb/LICENSE', 'src/univalue/COPYING',
              'src/crypto/ctaes/COPYING', 'src/secp256k1/COPYING']:
        checksums = {digest(subprocess.check_output(['git','show',e['source']+':'+f])) for e in artifacts}
        assert len(checksums) == 1
        vendored[f] = checksums.pop()
    report = dict(snapshot=PIN, artifacts=artifacts, tools_observed=compilers, linux_runtime=linux,
                  windows_sources=win, windows_imports=imports, vendored=vendored)
    (target/'inventory.json').write_text(json.dumps(report, indent=2, sort_keys=True)+'\n')
    print('PASS', len(artifacts), 'archives,', len(linux), 'Linux runtime packages,',
          len(win), 'MinGW inputs and', len(vendored), 'project and embedded notices')


if __name__ == '__main__':
    if not __debug__ or len(sys.argv) != 3:
        sys.exit('Usage: dependencies.py SNAPSHOT_DIRECTORY OUTPUT_DIRECTORY')
    inventory(Path(sys.argv[1]), Path(sys.argv[2]))
