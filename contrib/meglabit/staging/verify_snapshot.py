"""Check a fixed MeglaBit regtest snapshot. Never extracts or runs packages."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

FILES = {
    'meglabit-regtest-dev.tar.gz': '18e31b66aeffb58a2c12c124d841e61ba511ff4f',
    'meglabit-regtest-seed.tar.gz': '18e31b66aeffb58a2c12c124d841e61ba511ff4f',
    'meglabit-qt-regtest-linux-x86_64.tar.gz': 'cae58e293f99fca2007e6b909478cfd2b41dda1f',
    'meglabit-regtest-win64.zip': '5a5a5d2b7b18d1bebb7fac1d3b198df2ee264539',
    'meglabit-recovery-eba16e0.zip': 'eba16e09e2fa4a89ee0a86a99511219005c3819d',
}


def manifest(root):
    items = []
    for name, commit in sorted(FILES.items()):
        path = root/name
        if path.is_symlink() or not path.is_file():
            raise ValueError('Expected regular file ' + name)
        digest = sha256()
        size = 0
        with path.open('rb') as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(block)
                size += len(block)
        items.append(dict(name=name, source=commit, size=size, sha256=digest.hexdigest()))
    data = dict(profile='meglabit-regtest', purpose='private rehearsal only',
                genesis='7a6e4d7e0a7c97071c2ca945dc5a9be1e8f476171eabdd819b2af84ba1636c39',
                artifacts=items)
    return (json.dumps(data, sort_keys=True, indent=2)+'\n').encode()


def verify(root, pin=None, key=None, signature=None, fingerprint=None):
    path = root/'snapshot.json'
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 16384:
        raise ValueError('Invalid manifest file')
    raw = path.read_bytes()
    if pin is not None:
        if any(x is not None for x in (key, signature, fingerprint)) or sha256(raw).hexdigest() != pin:
            raise ValueError('Manifest digest mismatch or conflicting options')
    else:
        if not key or not signature or not fingerprint or sha256(key).hexdigest() != fingerprint:
            raise ValueError('Missing signature material or untrusted public key')
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        from cryptography.exceptions import InvalidSignature
        try:
            Ed25519PublicKey.from_public_bytes(key).verify(signature, raw)
        except InvalidSignature as exc:
            raise ValueError('Invalid signature') from exc
    if manifest(root) != raw:
        raise ValueError('Snapshot content mismatch')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--digest')
    group.add_argument('--fingerprint')
    args = parser.parse_args()
    try:
        if args.digest is not None:
            verify(args.folder, pin=args.digest)
            print('Digest matched. No signature checked.')
        else:
            verify(args.folder, key=(args.folder/'snapshot.pub').read_bytes(),
                   signature=(args.folder/'snapshot.sig').read_bytes(), fingerprint=args.fingerprint)
            print('Signature matched the supplied key fingerprint.')
        print('Five private regtest artifacts verified.')
    except (ValueError, OSError, ImportError) as exc:
        sys.exit(str(exc))
