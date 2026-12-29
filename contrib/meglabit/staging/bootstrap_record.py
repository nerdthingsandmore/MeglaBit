"""Authenticate a short-lived loopback recovery card for the private outage drill."""
from dataclasses import dataclass
import json
import re

from cryptography.exceptions import InvalidSignature

from regional.seed_probe import GENESIS

DOMAIN = b'MeglaBit private recovery drill v1\x00'
SEED_REV = '4d151962eff291ae05d02713af23852eed4c6451'
SEED_PIN = 'cb9406e38899c3785f4f6aaf377babf553e7c231a6802ec4119a99b7efa762a0'
PROFILE = dict(version=1, network='meglabitreg', genesis=GENESIS, host='127.0.0.1',
               archive=SEED_PIN, source=SEED_REV)


def encode(record):
    return json.dumps(record, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('ascii')


@dataclass(frozen=True)
class Recovery:
    peer: int
    mirror: int
    issued: int
    expires: int

    def check_time(self, now):
        if not self.issued <= now < self.expires:
            raise ValueError('Recovery card outside validity period')


def authenticate(raw, signature, trusted_key, checkpoint, now):
    """Require a separately retained key and exact (height, hash) from before the outage."""
    if not 1 <= len(raw) <= 2048 or len(signature) != 64:
        raise ValueError('Invalid card length')
    try:
        trusted_key.verify(signature, DOMAIN + raw)
    except InvalidSignature as error:
        raise ValueError('Invalid recovery signature') from error
    try:
        record = json.loads(raw.decode('ascii'))
        if not isinstance(record, dict) or raw != encode(record):
            raise ValueError('Noncanonical recovery card')
    except (UnicodeError, RecursionError) as error:
        raise ValueError('Invalid recovery card') from error
    fixed = dict(PROFILE, height=checkpoint[0], block=checkpoint[1])
    fields = {'issued', 'expires', 'peer', 'mirror'}
    if set(record) != set(fixed) | fields or any(type(record[k]) is not int for k in fields):
        raise ValueError('Invalid recovery fields')
    if any(type(record[k]) is not type(v) or record[k] != v for k, v in fixed.items()):
        raise ValueError('Unexpected network, checkpoint or build')
    if (type(checkpoint[0]) is not int or checkpoint[0] < 1 or
            not re.fullmatch('[0-9a-f]{64}', checkpoint[1])):
        raise ValueError('Invalid trusted checkpoint')
    peer, mirror = record['peer'], record['mirror']
    if peer == mirror or not (1024 <= peer <= 65535 and 1024 <= mirror <= 65535):
        raise ValueError('Invalid loopback ports')
    issued, expires = record['issued'], record['expires']
    if not issued <= now < expires <= issued + 600:
        raise ValueError('Invalid validity window')
    return Recovery(peer, mirror, issued, expires)
