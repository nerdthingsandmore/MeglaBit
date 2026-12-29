"""Historical offline genesis exercise. Deliberately small non-production search."""
import io
import json
import struct
import sys
from pathlib import Path

from asert import decode
from beacon import FIXTURES, ROUND, load, verify
from regtest_genesis import hash256

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'test/functional'))
from test_framework.messages import CBlock

MESSAGE = b'MeglaBit offline rehearsal v1'
TIME = 1692803367 + 3 * (ROUND - 1)
BITS = 0x1f0fffff


def search(randomness, counters, nonces, *, version=1):
    if version not in (1, 2):
        raise ValueError('unknown exercise')
    message = MESSAGE if version == 1 else b'MeglaBit offline rehearsal v2'
    number = ROUND if version == 1 else 34930100
    timestamp = 1692803367 + 3 * (number - 1)
    if len(randomness) != 32 or not (0 < counters <= 65536 and 0 < nonces <= 65536):
        raise ValueError('rehearsal bounds')
    for counter in range(counters):
        script = (bytes([len(message)]) + message + b'\x20' + randomness +
                  b'\x04' + struct.pack('<I', counter))
        tx = (struct.pack('<I', 1) + b'\x01' + bytes(32) + b'\xff'*4
              + bytes([len(script)]) + script + b'\xff'*4
              + b'\x01' + bytes(8) + b'\x01\x6a' + bytes(4))
        root = hash256(tx)
        prefix = struct.pack('<I32s32sII', 1, bytes(32), root, timestamp, BITS)
        for nonce in range(nonces):
            header = prefix + struct.pack('<I', nonce)
            digest = hash256(header)
            if int.from_bytes(digest, 'little') <= decode(BITS):
                raw = header + b'\x01' + tx
                block = CBlock()
                block.deserialize(io.BytesIO(raw))
                if (block.serialize() != raw or not block.is_valid()
                        or block.calc_merkle_root() != int.from_bytes(root, 'little')
                        or block.hash != digest[::-1].hex()):
                    raise ValueError('framework mismatch')
                return dict(profile=f'offline-rehearsal-v{version}', round=number, timestamp=timestamp,
                            bits=hex(BITS), counter=counter, nonce=nonce, nonces_per_counter=nonces,
                            merkle=root[::-1].hex(), block_hash=block.hash, serialized=raw.hex())
    raise RuntimeError('search exhausted')


if __name__ == '__main__':
    randomness = bytes.fromhex(verify(load(FIXTURES / 'api.drand.sh-info.json'),
                                      load(FIXTURES / 'api.drand.sh-30000000.json')))
    result = search(randomness, 256, 256)
    if result['counter'] == 0:
        raise RuntimeError('rollover was not exercised')
    try:
        search(randomness, result['counter'], 256)
    except RuntimeError as error:
        if str(error) != 'search exhausted':
            raise
    else:
        raise RuntimeError('earlier solution')
    print(json.dumps(result, indent=2))
