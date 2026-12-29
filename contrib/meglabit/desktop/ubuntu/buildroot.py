"""Extract package files after checking the Ubuntu index and wallet runtime manifest."""
import apt
from hashlib import sha256
from pathlib import Path
import shlex
import subprocess
from urllib.parse import unquote

if not __debug__:
    raise RuntimeError('Assertions required')
cache = apt.Cache()
archives = [shlex.split(row)[1] for row in Path('deps.out').read_text().splitlines() if row.startswith("'")]
runtime = dict(row.split() for row in Path('original.tsv').read_text().splitlines())
total = len(runtime)
assert total == 60
entries = []
for archive in sorted(archives):
    assert Path(archive).name == archive
    path = Path('resolvecache')/archive
    name, version, arch = unquote(archive).split('_')
    ref = cache[name].candidate
    assert ref.version == version and any(origin.trusted for origin in ref.origins), name
    assert arch in ('amd64.deb', 'all.deb')
    digest = sha256(path.read_bytes()).hexdigest()
    assert digest == ref.record['SHA256'], name
    entries.append((name, version, digest, path))
    if name+':amd64' in runtime:
        assert runtime.pop(name+':amd64') == version, name
assert not runtime, runtime
Path('packages.tsv').write_text(''.join(f'{n}\t{v}\t{h}\n' for n, v, h, _ in entries))
print('PASS', len(archives), 'package hashes and', total, 'wallet runtime versions', flush=True)
root = Path('fresh')
root.mkdir()
for name in ('bin', 'sbin', 'lib', 'lib64'):
    (root/'usr'/name).mkdir(parents=True)
    (root/name).symlink_to('usr/'+name)
for _, _, _, path in entries:
    subprocess.run(['dpkg-deb', '-x', path, root], check=True)
print('PASS fresh package extraction', flush=True)
