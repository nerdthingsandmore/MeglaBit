#!/usr/bin/env python3
"""Check the canonical source manifest, including exact Git index coverage."""
from hashlib import sha256
import json
from pathlib import Path,PurePosixPath
import re
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[2]
MANIFEST='SOURCE_MANIFEST.json'


def unique_object(pairs):
    result={}
    for key,value in pairs:
        if key in result:
            raise ValueError('Repeated source path')
        result[key]=value
    return result


def verify(root):
    root=root.resolve()
    data=json.loads((root/MANIFEST).read_text(),object_pairs_hook=unique_object)
    if not isinstance(data,dict) or not data or MANIFEST in data:
        raise ValueError('Invalid source manifest')
    for name,expected in data.items():
        path=PurePosixPath(name)
        if (path.is_absolute() or '..' in path.parts or str(path)!=name or
                not isinstance(expected,str) or not re.fullmatch('[0-9a-f]{64}',expected)):
            raise ValueError('Invalid source record')
        file=root/name
        if file.is_symlink() or not file.is_file() or not file.resolve().is_relative_to(root):
            raise ValueError('Unexpected source file')
        if sha256(file.read_bytes()).hexdigest()!=expected:
            raise ValueError('Source content differs')
    if (root/'.git').exists():
        output=subprocess.check_output(['git','-C',str(root),'ls-files','-z'],timeout=30)
        tracked=set(output.decode().rstrip('\0').split('\0'))
        if tracked!=set(data)|{MANIFEST}:
            raise ValueError('Source manifest does not cover the exact Git index')
    return len(data)


if __name__=='__main__':
    try:
        count=verify(ROOT)
    except (OSError,ValueError,subprocess.SubprocessError):
        sys.exit('Source verification failed. Use a complete reviewed checkout or verified source archive.')
    print('PASS source manifest:',count,'files matched.')
