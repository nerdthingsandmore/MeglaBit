"""Build the pinned upstream blst source in a new private directory."""
import argparse
from hashlib import sha256
from io import BytesIO
import json,os,stat,subprocess,tarfile
from pathlib import Path,PurePosixPath
from urllib.request import Request,urlopen

COMMIT='e7f90de551e8df682f3cc99067d204d8b90d27ad'
VERSION='0.3.16'
URL='https://codeload.github.com/supranational/blst/tar.gz/'+COMMIT
DIGEST='d0dd93537bcfcb68375826597835908dfc6b9bf0b31ceadde249e038e630db74'
LIMIT=16*1024*1024

def require(ok,message):
    if not ok:raise ValueError(message)

def build(work,archive=None):
    require(os.geteuid()!=0 and not work.exists() and not work.is_symlink(),'Use an ordinary account and new build directory')
    if archive:
        fd=os.open(archive,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,'rb') as f:
            st=os.fstat(f.fileno());require(stat.S_ISREG(st.st_mode) and st.st_size<=LIMIT,'Invalid archive')
            raw=f.read(LIMIT+1)
    else:
        with urlopen(Request(URL,headers={'User-Agent':'MeglaBit-source-build/1'}),timeout=60) as response:
            require(response.status==200 and response.url.startswith('https://'),'Source download failed');raw=response.read(LIMIT+1)
    require(0<len(raw)<=LIMIT and sha256(raw).hexdigest()==DIGEST,'blst source checksum mismatch')
    with tarfile.open(fileobj=BytesIO(raw),mode='r:gz') as tar:
        members=tar.getmembers();require(0<len(members)<=4096,'Excessive source entries');seen=set();total=0
        for m in members:
            p=PurePosixPath(m.name)
            require(not p.is_absolute() and '..' not in p.parts and '\\' not in m.name and p.as_posix()==m.name.rstrip('/')
                    and p.parts[0]=='blst-'+COMMIT and m.name not in seen and (m.isfile() or m.isdir()) and not m.issparse(),'Unsafe source entry')
            seen.add(m.name);total+=m.size;require(total<=64*1024*1024,'Excessive source size')
        work.mkdir(mode=0o700);tar.extractall(work,members=members,filter='data')
    source=work/('blst-'+COMMIT)
    subprocess.run(['sh','build.sh'],cwd=source,check=True,timeout=180)
    library=source/'libblst.a';require(library.is_file() and not library.is_symlink(),'Static library missing')
    licenses=work/'licenses';licenses.mkdir(mode=0o700);(licenses/'blst-LICENSE').write_bytes((source/'LICENSE').read_bytes())
    record={'schema':'meglabit-blst-build-v1','version':VERSION,'commit':COMMIT,'source_url':URL,'source_sha256':DIGEST,
            'library_sha256':sha256(library.read_bytes()).hexdigest(),'license_sha256':sha256((source/'LICENSE').read_bytes()).hexdigest(),
            'production_release_acceptance':None}
    (work/'BUILD_RECEIPT.json').write_text(json.dumps(record,indent=2)+'\n')
    print('Built pinned blst '+VERSION+'; no system library changed.',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--work',type=Path,required=True);p.add_argument('--archive',type=Path);a=p.parse_args();os.umask(0o077)
    try:build(a.work,a.archive)
    except (OSError,ValueError,tarfile.TarError,subprocess.SubprocessError) as error:p.exit(1,'blst build incomplete: '+str(error)+'\n')
