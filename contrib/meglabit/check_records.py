"""Read the three historical V2 rehearsal records offline. Never run the supplied program."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import sys

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

sys.path.insert(0, str(Path(__file__).resolve().parent))
from beacon import CHAIN, KEY, unique, verify
from rehearse import search

ROUND = 34930100
PURPOSE = 'MeglaBit historical V2 exercise only'
DOMAIN = b'MeglaBit/fixture/v2/manifest\x00'
SOURCE = 'eba35b6365d694112565e6cd5bf6512ac5ab8be9'
PROGRAM = 'meglabit-ceremonyd'
SIZE = 8451296
PIN = 'c7a03d2652209e9b844b3ad9a951d09471d467b8c9fd26732ddcec63a9a7e335'
NAMES = {'commitment.json', 'manifest.json', 'signature.json', 'genesis.json'}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def encode(obj):
    return (json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=True,
                       allow_nan=False)+'\n').encode('ascii')


def record(kind, **fields):
    return encode(dict(purpose=PURPOSE, kind=kind, format=1, hash_algorithm='SHA-256', **fields))


def commitment():
    """This record depends on neither built bytes nor any beacon output."""
    return record('commitment', profile='offline-rehearsal-v2', source=SOURCE,
                  beacon=dict(chain=CHAIN, public_key=KEY, scheme='bls-unchained-g1-rfc9380',
                              period=3, start=1692803367, round=ROUND, encoding='MBQR0002'),
                  genesis=dict(version=1, previous='00'*32, bits='1f0fffff', hash='SHA-256d',
                               timestamp=1797593664, text='MeglaBit offline rehearsal v2',
                               coinbase='v1-text-randomness-counter-le32', subsidy='0', output='6a',
                               counters=256, nonces_per_counter=256, order='counter-then-nonce'))


def manifest(inputs, fingerprint):
    return record('manifest', commitment_sha256=digest(inputs), profile='offline-rehearsal-v2',
                  source=SOURCE, scheme='Ed25519', fingerprint=fingerprint,
                  distribution='offline-fixture-only',
                  artifact=dict(filename=PROGRAM, platform='linux-x86_64', bytes=SIZE, sha256=PIN))


def envelope(raw_key, signature):
    return record('detached-signature', public_key=raw_key.hex(), fingerprint=digest(raw_key),
                  scheme='Ed25519', signature=signature.hex())


def evidence(inputs, release, info, proof, result):
    return record('genesis', commitment_sha256=digest(inputs), manifest_sha256=digest(release),
                  info=info, proof=proof, result=result, header=result['serialized'][:160],
                  independent_witnesses=[])


def read_file(path, limit):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        meta = os.fstat(stream.fileno())
        require(stat.S_ISREG(meta.st_mode) and 0 < meta.st_size <= limit, 'Invalid file type or size')
        raw = stream.read(limit+1)
        require(len(raw) == meta.st_size, 'File size changed')
        return raw


def parse(raw):
    try:
        obj = json.loads(raw.decode('ascii'), object_pairs_hook=unique)
        require(type(obj) is dict and encode(obj) == raw, 'Not a canonical record')
    except (UnicodeError, RecursionError) as error:
        raise ValueError('Invalid record') from error
    return obj


def binary(obj, name, size):
    value = obj.get(name)
    require(isinstance(value, str) and re.fullmatch('[0-9a-f]{%d}' % (size*2), value), 'Invalid '+name)
    return bytes.fromhex(value)


def program(path):
    data = read_file(path, SIZE)
    require(path.name == PROGRAM and len(data) == SIZE and digest(data) == PIN, 'Program mismatch')
    return data


def check(folder, path, fingerprint):
    require(re.fullmatch('[0-9a-f]{64}', fingerprint), 'Expected a separate test fingerprint')
    require(not folder.is_symlink() and folder.is_dir(), 'Invalid record directory')
    require({p.name for p in folder.iterdir()} == NAMES, 'Unexpected record set')
    inputs = read_file(folder/'commitment.json', 4096)
    require(inputs == commitment(), 'Unexpected commitment')
    release = read_file(folder/'manifest.json', 4096)
    raw = read_file(folder/'signature.json', 2048)
    sig = parse(raw)
    key = binary(sig, 'public_key', 32)
    require(digest(key) == fingerprint, 'Untrusted test key')
    signature = binary(sig, 'signature', 64)
    require(raw == envelope(key, signature), 'Unexpected signature format')
    try:
        Ed25519PublicKey.from_public_bytes(key).verify(signature, DOMAIN+release)
    except InvalidSignature as error:
        raise ValueError('Invalid manifest signature') from error
    require(release == manifest(inputs, fingerprint), 'Unexpected manifest')
    program(path)
    raw = read_file(folder/'genesis.json', 8192)
    genesis = parse(raw)
    require(genesis.get('commitment_sha256') == digest(inputs) and
            genesis.get('manifest_sha256') == digest(release), 'Unrelated genesis record')
    info, proof = genesis.get('info'), genesis.get('proof')
    randomness = verify(info, proof, expected_round=ROUND)
    result = search(bytes.fromhex(randomness), 256, 256, version=2)
    require(raw == evidence(inputs, release, info, proof, result), 'Genesis reconstruction mismatch')
    return dict(exercise=PURPOSE, round=ROUND, genesis=result['block_hash'],
                counter=result['counter'], nonce=result['nonce'], source=SOURCE,
                commitment_sha256=digest(inputs), manifest_sha256=digest(release),
                genesis_sha256=digest(raw), program_sha256=PIN, fingerprint=fingerprint)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('program', type=Path)
    parser.add_argument('--test-fingerprint', required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(check(args.folder, args.program, args.test_fingerprint), sort_keys=True))
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, 'HOLD historical exercise. '+str(error)+'\n')
