#!/usr/bin/env python3
"""Check private archive contents and executable revision labels without running them."""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
import stat
import subprocess
import tarfile
import zipfile

LIMIT = 128 * 1024 * 1024
NODES = ('meglabitd', 'meglabit-cli')
DESKTOP = NODES + ('meglabit-qt',)
PROGRAMS = {
    'meglabit-regtest-dev': NODES,
    'meglabit-regtest-seed': NODES,
    'meglabit-qt-regtest-linux-x86_64': DESKTOP,
    'meglabit-regtest-win64': tuple(p+'.exe' for p in DESKTOP),
}
VERSION = re.compile(rb'\x00v29\.2\.0-([^\x00]{1,64})(?=\x00)')


def require(condition, error):
    if not condition:
        raise ValueError(error)


def git(*args):
    return subprocess.check_output(['git', *args], text=True).strip()


def checked_head():
    require(not git('status', '--porcelain', '--untracked-files=all'), 'record source changes first')
    return git('rev-parse', '--verify', 'HEAD')


def read_files(blob):
    files = {}
    seen = set()
    leaves = set()
    total = 0
    root = None

    def add(name, size, directory, read):
        nonlocal root, total
        require(len(seen) < 128 and name not in seen, 'duplicate or excessive entries')
        seen.add(name)
        parts = name.split('/')
        require(all(re.fullmatch(r'[A-Za-z0-9_.+-]{1,255}', p) and p not in ('.', '..') for p in parts),
                'invalid package path')
        if root is None:
            root = parts[0]
        require(parts[0] == root and root in PROGRAMS, 'unknown or mixed package roots')
        if directory:
            require(len(parts) == 1 and size == 0, 'unexpected directory')
            return
        require(len(parts) > 1 and 0 <= size <= LIMIT-total, 'unexpected member or size')
        # A checksum list can describe files that cannot coexist after installation.
        relative = parts[1:]
        if root == 'meglabit-regtest-win64':
            relative = [p.lower() for p in relative]
            for part in relative:
                require(not part.endswith('.') and not re.fullmatch(
                    r'con|prn|aux|nul|com[1-9]|lpt[1-9]', part.partition('.')[0]), 'invalid Windows name')
        key = '/'.join(relative)
        require(key not in leaves, 'conflicting package path')
        require(not any(key.startswith(other+'/') or other.startswith(key+'/') for other in leaves),
                'file used as a package directory')
        leaves.add(key)
        total += size
        data = read()
        require(len(data) == size, 'incomplete member')
        files['/'.join(parts[1:])] = data

    if blob.startswith(b'PK\x03\x04'):
        with zipfile.ZipFile(BytesIO(blob)) as archive:
            for member in archive.infolist():
                mode = stat.S_IFMT(member.external_attr >> 16)
                require(mode in (0, stat.S_IFREG) and not member.is_dir() and member.orig_filename == member.filename,
                        'unexpected ZIP member')
                add(member.filename, member.file_size, False, lambda: archive.read(member))
        require(root == 'meglabit-regtest-win64', 'expected Windows package')
    else:
        with tarfile.open(fileobj=BytesIO(blob), mode='r:gz') as archive:
            for member in archive:
                require(member.isdir() or (member.isfile() and not member.issparse()), 'unexpected tar member')
                add(member.name, member.size, member.isdir(), lambda: archive.extractfile(member).read())
        require(root and root != 'meglabit-regtest-win64', 'expected Linux package')
    return root, files


def verify(root, files, revision, checkout=False):
    require(re.fullmatch('[a-f0-9]{40}', revision), 'full revision required')
    require(files.get('SOURCE') == (revision+'\n').encode(), 'source revision mismatch')
    sums = files.get('SHA256SUMS', b'').splitlines()
    expected = {sha256(data).hexdigest().encode()+b'  '+name.encode()
                for name, data in files.items() if name != 'SHA256SUMS'}
    require(len(sums) == len(expected) and set(sums) == expected, 'file checksum list mismatch')
    suffixes = set()
    found = set()
    for name, data in files.items():
        if not data.startswith((b'\x7fELF', b'MZ')):
            continue
        require(name in PROGRAMS[root], 'unexpected executable')
        require(data.startswith(b'MZ' if name.endswith('.exe') else b'\x7fELF'), 'wrong program format')
        markers = set(VERSION.findall(data))
        require(len(markers) == 1, name+' missing or ambiguous build label')
        marker, = markers
        require(re.fullmatch(rb'[a-f0-9]{7,40}', marker) and revision.startswith(marker.decode()),
                name+' does not match SOURCE, rebuild before packaging')
        suffixes.add(marker.decode())
        found.add(name)
    require(found == set(PROGRAMS[root]), 'missing program')
    require(len(suffixes) == 1, 'inconsistent revision lengths')
    suffix, = suffixes
    if checkout:
        require(git('rev-parse', '--disambiguate='+suffix) == revision, 'ambiguous source abbreviation')
        require(checked_head() == revision, 'checkout changed')
    return len(found)


def inspect(path, revision, pin=None, checkout=False):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= LIMIT, 'invalid package')
    blob = path.read_bytes()
    digest = sha256(blob).hexdigest()
    if pin is not None:
        require(digest == pin, 'archive digest mismatch')
    root, files = read_files(blob)
    count = verify(root, files, revision, checkout)
    return dict(package=root, revision=revision, sha256=digest, files=len(files)-1,
                executables=count, bytes=len(blob))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--checkout', action='store_true', help='compare against a clean local build checkout')
    group.add_argument('--revision', help='expected full source commit for an existing private archive')
    parser.add_argument('--sha256')
    parser.add_argument('archive', type=Path)
    args = parser.parse_args()
    if not args.checkout and not args.sha256:
        parser.error('--revision requires a separate expected --sha256')
    try:
        revision = checked_head() if args.checkout else args.revision
        record = inspect(args.archive, revision, args.sha256, args.checkout)
    except (OSError, ValueError, EOFError, tarfile.TarError, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
        parser.exit(1, 'Package rejected: '+str(exc)+'\n')
    print('PASS {package} revision {revision}, {executables} executables, {files} file checksums'.format(**record))


if __name__ == '__main__':
    main()
