"""Rehearse a second copy with throwaway signing keys."""
from hashlib import sha256
from pathlib import Path
import shutil
import sys
import tempfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from verify_snapshot import FILES, manifest, verify


def reject(copy, label, **options):
    try:
        verify(copy, **options)
    except ValueError as exc:
        print('Rejected', label, '-', exc)
    else:
        raise RuntimeError('Unexpected acceptance: ' + label)


def run(source):
    raw = manifest(source)
    pin = sha256(raw).hexdigest()
    verify(source, pin=pin)
    key = Ed25519PrivateKey.generate()
    pub = key.public_key().public_bytes_raw()
    signed = dict(key=pub, signature=key.sign(raw), fingerprint=sha256(pub).hexdigest())
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp)
        for name in [*FILES, 'snapshot.json']:
            shutil.copyfile(source/name, copy/name)
        verify(copy, **signed)
        print('Local copy passed', pin)
        reject(copy, 'no trust input')
        reject(copy, 'wrong digest', pin='0'*64)
        reject(copy, 'missing signature', **dict(signed, signature=None))
        reject(copy, 'wrong signature', **dict(signed, signature=bytes(64)))
        other = Ed25519PrivateKey.generate()
        reject(copy, 'substituted signer', **dict(signed, key=other.public_key().public_bytes_raw(),
                                            signature=other.sign(raw)))
        doc = copy/'snapshot.json'
        changed = raw.replace(b'meglabit-regtest', b'meglabit-mainnet')
        doc.write_bytes(changed)
        reject(copy, 'edited manifest', **signed)
        reject(copy, 'signed wrong profile', **dict(signed, signature=key.sign(changed)))
        doc.write_bytes(raw)
        for name in FILES:
            path = copy/name
            with path.open('r+b') as f:
                first = f.read(1)[0]
                f.seek(0)
                f.write(bytes([first ^ 1]))
            reject(copy, 'one-bit change in '+name, **signed)
            path.unlink()
            reject(copy, 'missing '+name, **signed)
            path.symlink_to((source/name).resolve())
            reject(copy, 'symlink '+name, **signed)
            path.unlink()
            shutil.copyfile(source/name, path)
        verify(copy, **signed)
        verify(copy, pin=pin)
        print('Restored copy passed signature and digest checks')


if __name__ == '__main__':
    run(Path(sys.argv[1]))
