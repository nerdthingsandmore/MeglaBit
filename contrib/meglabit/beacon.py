"""Offline historical Quicknet rehearsal only. No production trust configuration."""
import hashlib
import json
import re
from pathlib import Path

from py_ecc.bls.hash_to_curve import hash_to_G1
from py_ecc.bls.point_compression import decompress_G1, decompress_G2
from py_ecc.optimized_bls12_381 import G2, curve_order, is_inf, multiply, pairing

ROUND = 30000000
CHAIN = '52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971'
KEY = ('83cf0f2896adee7eb8b5f01fcad3912212c437e0073e911fb90022d3e760183c'
       '8c4b450b6a0a6c3ac6a5776a2d1064510d1fec758c921cc22b0e17e63aaf4bc'
       'b5ed66304de9cf809bd274ca73bab4af5a6e9c76a4bc09e76eae8991ef5ece45a')
DST = b'BLS_SIG_BLS12381G1_XMD:SHA-256_SSWU_RO_NUL_'
FIXTURES = Path(__file__).resolve().parents[2] / 'test/fixtures/meglabit/quicknet'


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('duplicate property')
    return obj


def load(path):
    with path.open('rb') as stream:
        data = stream.read(4097)
    if len(data) > 4096:
        raise ValueError('oversized input')
    return json.loads(data.decode('utf-8'), object_pairs_hook=unique)


def verify(info, proof, *, expected_round=ROUND):
    if type(info) is not dict or set(info) != {
            'hash', 'schemeID', 'public_key', 'period', 'genesis_time', 'metadata', 'groupHash'}:
        raise ValueError('wrong chain')
    if (type(info['period']) is not int or type(info['genesis_time']) is not int or
            info['groupHash'] != 'f477d5c89f21a17c863a7f937c6a6d15859414d2be09cd448d4279af331c5d3e'):
        raise ValueError('wrong chain')
    if (
            info['hash'], info['schemeID'], info['public_key'], info['period'],
            info['genesis_time'], info['metadata']) != (
            CHAIN, 'bls-unchained-g1-rfc9380', KEY, 3, 1692803367, {'beaconID': 'quicknet'}):
        raise ValueError('wrong chain')
    if type(proof) is not dict or set(proof) != {'round', 'signature', 'randomness'}:
        raise ValueError('wrong proof schema')
    if type(proof['round']) is not int or proof['round'] != expected_round:
        raise ValueError('wrong round')
    if not isinstance(proof['signature'], str) or not re.fullmatch('[0-9a-f]{96}', proof['signature']):
        raise ValueError('bad signature encoding')
    raw = bytes.fromhex(proof['signature'])
    if hashlib.sha256(raw).hexdigest() != proof['randomness']:
        raise ValueError('wrong randomness')
    sig = decompress_G1(int.from_bytes(raw, 'big'))
    key = decompress_G2((int(KEY[:96], 16), int(KEY[96:], 16)))
    for point in (key, sig):
        if is_inf(point) or not is_inf(multiply(point, curve_order)):
            raise ValueError('invalid subgroup')
    digest = hashlib.sha256(expected_round.to_bytes(8, 'big')).digest()
    message = hash_to_G1(digest, DST, hashlib.sha256)
    if pairing(G2, sig) != pairing(key, message):
        raise ValueError('invalid signature')
    return proof['randomness']


if __name__ == '__main__':
    chain = load(FIXTURES / 'api.drand.sh-info.json')
    beacon = load(FIXTURES / 'api.drand.sh-30000000.json')
    print(ROUND, verify(chain, beacon))
    flipped = bytes([bytes.fromhex(beacon['signature'])[0] ^ 32]) + bytes.fromhex(beacon['signature'])[1:]
    for metadata, record, reason in [
            (dict(chain, hash='0'*64), beacon, 'wrong chain'),
            (dict(chain, public_key='0'*192), beacon, 'wrong chain'),
            (chain, dict(beacon, round=ROUND+1), 'wrong round'),
            (chain, dict(beacon, randomness='0'*64), 'wrong randomness'),
            (chain, dict(beacon, signature='ab'), 'bad signature encoding'),
            (chain, dict(beacon, signature=flipped.hex(),
                         randomness=hashlib.sha256(flipped).hexdigest()), 'invalid signature')]:
        try:
            verify(metadata, record)
        except ValueError as error:
            if str(error) != reason:
                raise
            print('Rejected', reason)
        else:
            raise RuntimeError('accepted invalid beacon')
