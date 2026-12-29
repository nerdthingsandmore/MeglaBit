"""Allowlisted Windows test package. Run at the root of a clean checkout."""
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import zipfile

name = 'meglabit-regtest-win64'
out = Path(sys.argv[1]).resolve()
out.mkdir(exist_ok=True, parents=True)
prefix = 'x86_64-w64-mingw32-'
build = Path('build/megb-win/src')
items = {'COPYING': Path('COPYING').read_bytes(),
         'README.txt': Path('doc/meglabit/windows.md').read_bytes(),
         'check.py': Path('contrib/meglabit/windows/check.py').read_bytes(),
         'SOURCE': subprocess.check_output(['git', 'rev-parse', 'HEAD'])}
if subprocess.check_output(['git', 'status', '--porcelain']):
    raise RuntimeError('Record source changes before packaging')
with tempfile.TemporaryDirectory() as tmp:
    for program in ('meglabitd.exe', 'meglabit-cli.exe', 'qt/meglabit-qt.exe'):
        exe = Path(tmp) / Path(program).name
        # MinGW strip otherwise writes the packaging time into the PE header.
        subprocess.run([prefix+'strip', '--preserve-dates', '--strip-unneeded',
                        '-o', exe, build/program], check=True)
        subprocess.run([sys.executable, 'contrib/devtools/security-check.py', exe],
                       env=dict(os.environ, OBJDUMP=prefix+'objdump'), check=True)
        info = subprocess.check_output([prefix+'objdump', '-p', exe], text=True)
        if 'pei-x86-64' not in info:
            raise ValueError('Expected a 64-bit PE')
        dlls = sorted(set(re.findall(r'DLL Name: (\S+)', info)))
        if any(re.search(r'^(lib|qt5|boost)', dll, re.I) for dll in dlls):
            raise ValueError(dlls)
        items[exe.name] = exe.read_bytes()
        items['imports/'+exe.name+'.txt'] = ('\n'.join(dlls)+'\n').encode()
        print(exe.name, dlls)

for license_path in ('src/leveldb/LICENSE', 'src/univalue/COPYING',
                     'src/secp256k1/COPYING', 'src/crypto/ctaes/COPYING'):
    items['notices/'+license_path] = Path(license_path).read_bytes()

for pattern in ('qtbase-*', 'db-*.tar.gz', 'openssl-3.5.10.tar.gz', 'boost_*', 'libevent-*',
                'gmp-*', 'qrencode-*', 'zlib-*'):
    source, = list(Path('depends/sources').glob(pattern))
    if pattern.startswith('openssl-'):
        if hashlib.sha256(source.read_bytes()).hexdigest() != '809c73022dfbda5dc7c6c6908cb838d59cbbace61c02f4e6b5cbf0b3c456ca03':
            raise ValueError('Unexpected OpenSSL source archive')
        header = Path('depends/x86_64-w64-mingw32/include/openssl/opensslv.h').read_text()
        if not re.search(r'OPENSSL_VERSION_STR\s+"3\.5\.10"', header):
            raise ValueError('Windows OpenSSL headers do not match the selected source')
    found = 0
    with tarfile.open(source) as archive:
        for member in archive:
            parts = Path(member.name).parts
            if len(parts) != 2 or not member.isfile():
                continue
            if not (re.fullmatch(r'(LICENSE|COPYING|LICENCE|COPYRIGHT)([._v].*)?', parts[1], re.I)
                    or (pattern == 'zlib-*' and parts[1] == 'README')):
                continue
            if 'QT-LICENSE-AGREEMENT' in parts[1]:
                continue
            items['notices/'+parts[0]+'/'+parts[1]] = archive.extractfile(member).read()
            found += 1
    if not found:
        raise RuntimeError('Missing dependency notices for '+source.name)
items['SHA256SUMS'] = ''.join(hashlib.sha256(blob).hexdigest()+'  '+path+'\n'
                               for path, blob in sorted(items.items())).encode()
target = out/(name+'.zip')
checker = Path(__file__).resolve().parents[1]/'staging'/'check_revision.py'
with tempfile.TemporaryDirectory() as scratch:
    candidate = Path(scratch)/target.name
    with zipfile.ZipFile(candidate, 'w') as package:
        for path, data in sorted(items.items()):
            package.writestr(zipfile.ZipInfo(name+'/'+path), data, zipfile.ZIP_DEFLATED)
    subprocess.run([sys.executable, '-IB', checker, '--checkout', candidate], check=True)
    digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(dir=out) as staging:
        checked = Path(staging)/target.name
        checked.write_bytes(candidate.read_bytes())
        sums = Path(staging)/(target.name+'.sha256')
        sums.write_text(digest+'  '+target.name+'\n')
        checked.replace(target)
        sums.replace(out/sums.name)
print(target, digest)
