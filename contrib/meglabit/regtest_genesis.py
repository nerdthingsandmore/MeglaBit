#!/usr/bin/env python3
"""Independent standard-library oracle for the development genesis fixture."""
import hashlib
import json
import struct


def hash256(data):
    return hashlib.sha256(hashlib.sha256(data).digest()).digest()


def derive():
    message = b"MeglaBit deterministic regtest only"
    script = bytes.fromhex("04ffff001d0104") + bytes([len(message)]) + message
    transaction = (struct.pack("<I", 1) + b"\x01" + bytes(32) + bytes.fromhex("ffffffff")
                   + bytes([len(script)]) + script + bytes.fromhex("ffffffff")
                   + b"\x01" + struct.pack("<Q", 0) + b"\x01\x6a" + bytes(4))
    merkle = hash256(transaction)
    target = 0x7FFFFF << (8 * (0x20 - 3))
    for nonce in range(2**32):
        header = (struct.pack("<I", 1) + bytes(32) + merkle
                  + struct.pack("<III", 1296688602, 0x207FFFFF, nonce))
        digest = hash256(header)
        if int.from_bytes(digest, "little") <= target:
            return dict(message=message.decode(), timestamp=1296688602, nonce=nonce,
                        bits="207fffff", tx_hex=transaction.hex(), header_hex=header.hex(),
                        merkle_root=merkle[::-1].hex(), genesis_hash=digest[::-1].hex())
    raise RuntimeError("No valid nonce in the fixed development search range")


if __name__ == "__main__":
    print(json.dumps(derive(), indent=2))
