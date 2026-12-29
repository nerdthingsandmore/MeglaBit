"""Build the pinned libevent security release in a new, private build directory."""
import argparse
import difflib
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import tarfile
from urllib.request import Request, urlopen

VERSION = '2.1.13-stable'
ARCHIVE = 'libevent-'+VERSION+'.tar.gz'
URL = 'https://github.com/libevent/libevent/releases/download/release-'+VERSION+'/'+ARCHIVE
DIGEST = 'f7e9383b8c0baa81b687e5b5eecc01beefaf1b19b64151d95ed61647fe7a315c'
MAX_ARCHIVE = 16*1024*1024
MAX_SOURCE = 32*1024*1024


def require(value, message):
    if not value:
        raise ValueError(message)


def archive_bytes(path=None):
    if path is None:
        with urlopen(Request(URL,headers={'User-Agent':'MeglaBit-source-build/1'}),timeout=60) as response:
            require(response.status == 200 and response.url.startswith('https://'), 'Source download failed')
            raw = response.read(MAX_ARCHIVE+1)
    else:
        fd = os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,'rb') as source:
            info = os.fstat(source.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_size <= MAX_ARCHIVE, 'Invalid source archive')
            raw = source.read(MAX_ARCHIVE+1)
    require(0 < len(raw) <= MAX_ARCHIVE and sha256(raw).hexdigest() == DIGEST, 'Source archive checksum mismatch')
    return raw


def extract(raw, destination):
    with tarfile.open(fileobj=BytesIO(raw),mode='r:gz') as source:
        members = source.getmembers()
        require(0 < len(members) <= 4096, 'Excessive source entry count')
        names, total = set(), 0
        for member in members:
            path = PurePosixPath(member.name)
            require(not path.is_absolute() and '..' not in path.parts and '\\' not in member.name
                    and path.as_posix() == member.name.rstrip('/')
                    and path.parts[0] == 'libevent-'+VERSION, 'Invalid source path')
            require(member.name not in names and (member.isfile() or member.isdir())
                    and not member.issparse(), 'Invalid or duplicate source entry')
            names.add(member.name)
            total += member.size
            require(total <= MAX_SOURCE, 'Excessive expanded source')
        source.extractall(destination,members=members,filter='data')



def correct_test_fixtures(source, work):
    patches = []
    fixture = source/'test/regress_util.c'
    before = fixture.read_text()
    declaration = 'struct evutil_monotonic_timer timer;'
    require(before.count(declaration) == 2, 'Unexpected upstream timer fixtures')
    after = before.replace(declaration,'struct evutil_monotonic_timer timer = {0};')
    patches.append(('test/regress_util.c',before,after))
    # The stress test assumes some of 1,000 DNS replies take more than 10 ms.
    # Fast runners can resolve every request before the cancellation timer.
    # Queue the first cancellation before dispatch; keep the other 999 timers,
    # all existing assertions and every production library file unchanged.
    fixture = source/'test/regress_dns.c'
    before = fixture.read_text()
    original = '\tevent_add(&status->cancel_event, &tv);\n\t++gaic_pending;'
    replacement = ('\tif (gaic_pending == 0)\n'
        '\t\tevent_active(&status->cancel_event, EV_TIMEOUT, 1);\n'
        '\telse\n\t\tevent_add(&status->cancel_event, &tv);\n\t++gaic_pending;')
    require(before.count(original) == 1, 'Unexpected upstream DNS fixture')
    patches.append(('test/regress_dns.c',before,before.replace(original,replacement)))
    patch = ''.join(''.join(difflib.unified_diff(before.splitlines(True),after.splitlines(True),
        fromfile='a/'+name,tofile='b/'+name)) for name,before,after in patches)
    (work/'UPSTREAM_TEST_PATCH.diff').write_text(patch)
    for name,before,after in patches:
        (source/name).write_text(after)
    return sha256(patch.encode()).hexdigest()


def build(work, archive=None, tests=False):
    require(os.geteuid() != 0, 'Use an ordinary user account')
    require(not work.exists() and not work.is_symlink(), 'Use a new libevent build directory')
    # Check bytes before creating output or executing any upstream build code.
    raw = archive_bytes(archive)
    work.mkdir(mode=0o700)
    work = work.resolve()
    (work/ARCHIVE).write_bytes(raw)
    extract(raw,work)
    source = work/('libevent-'+VERSION)
    patch_digest = correct_test_fixtures(source,work) if tests else None
    output, prefix = work/'build', work/'prefix'
    command = ['cmake','-S',str(source),'-B',str(output),'-G','Ninja',
        '-DCMAKE_BUILD_TYPE=Release','-DCMAKE_POSITION_INDEPENDENT_CODE=ON',
        '-DCMAKE_C_FLAGS_RELEASE=-O2 -fstack-protector-all -U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=2',
        '-DCMAKE_INSTALL_PREFIX='+str(prefix),'-DEVENT_INSTALL_LIB_DIR=lib',
        '-DEVENT__LIBRARY_TYPE=STATIC','-DEVENT__DISABLE_OPENSSL=ON',
        '-DEVENT__DISABLE_SAMPLES=ON','-DEVENT__DISABLE_BENCHMARK=ON',
        '-DEVENT__DISABLE_TESTS='+('OFF' if tests else 'ON'),
        '-DEVENT__DISABLE_REGRESS='+('OFF' if tests else 'ON')]
    subprocess.run(command,check=True,timeout=300)
    subprocess.run(['cmake','--build',str(output),'-j2'],check=True,timeout=600)
    if tests:
        subprocess.run(['ctest','--test-dir',str(output),'-j1','--output-on-failure','--timeout','180'],check=True,timeout=2400)
    subprocess.run(['cmake','--install',str(output)],check=True,timeout=120)
    libraries = {}
    for name in ('libevent.a','libevent_pthreads.a'):
        path = prefix/'lib'/name
        require(path.is_file() and not path.is_symlink(), 'Static library missing: '+name)
        libraries[name] = sha256(path.read_bytes()).hexdigest()
    license_path = work/'licenses/libevent-LICENSE'
    license_path.parent.mkdir(mode=0o700)
    shutil.copyfile(source/'LICENSE',license_path)
    receipt = dict(schema='meglabit-libevent-build-v1',version=VERSION,source_url=URL,
        source_archive_sha256=DIGEST,static_libraries=libraries,openssl_support=False,
        upstream_tests_executed=tests,license_sha256=sha256(license_path.read_bytes()).hexdigest(),
        upstream_test_fixture_patch_sha256=patch_digest,
        release_security_approval=None)
    (work/'BUILD_RECEIPT.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print('Built pinned libevent '+VERSION+'; system libraries were not changed.',flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work',type=Path,required=True)
    parser.add_argument('--archive',type=Path,help='optional offline copy of the exact pinned archive')
    parser.add_argument('--run-upstream-tests',action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    try:
        build(args.work,args.archive,args.run_upstream_tests)
    except (OSError,ValueError,tarfile.TarError,subprocess.SubprocessError) as error:
        parser.exit(1,'Libevent build incomplete: '+str(error)+'\n')
