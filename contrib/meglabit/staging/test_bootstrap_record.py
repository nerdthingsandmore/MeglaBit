"""Only disposable private keys and invented network observations."""
from pathlib import Path
import sys
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bootstrap_record import DOMAIN, PROFILE, Recovery, authenticate, encode
from seed_config import render


class TestSeedConfig(unittest.TestCase):
    def test_invalid_config(self):
        for invalid in ('{{ port }}', '1500\nregtest=0', 'host', True, 1000, 65536, 3000):
            with self.assertRaises(ValueError):
                render(2000, 3000, 4000, invalid)

    def test_only_loopback_peers(self):
        config = render(2000, 3000, 4000, 5000)
        self.assertIn('regtest=1\n', config)
        self.assertEqual([line for line in config.splitlines() if line.startswith('addnode=')],
                         ['addnode=127.0.0.1:4000', 'addnode=127.0.0.1:5000'])


class TestRecovery(unittest.TestCase):
    def setUp(self):
        self.key = Ed25519PrivateKey.generate()
        self.checkpoint = (102, 'a' * 64)
        self.card = dict(PROFILE, height=102, block='a'*64, peer=24000, mirror=25000,
                         issued=100, expires=700)
        self.raw = encode(self.card)
        self.signature = self.key.sign(DOMAIN + self.raw)

    def read(self, raw, signature, now=100):
        return authenticate(raw, signature, self.key.public_key(), self.checkpoint, now)

    def reject_signed(self, raw):
        with self.assertRaises(ValueError):
            self.read(raw, self.key.sign(DOMAIN + raw))

    def test_validity_boundaries(self):
        for now in (100, 699):
            result = self.read(self.raw, self.signature, now)
            self.assertEqual(Recovery(24000, 25000, 100, 700), result)
            for late_or_early in (99, 700):
                with self.assertRaises(ValueError):
                    result.check_time(late_or_early)
        for now in (99, 700):
            with self.assertRaises(ValueError):
                self.read(self.raw, self.signature, now)

    def test_signature_and_purpose(self):
        for sig in (b'', self.signature[:-1], self.key.sign(self.raw),
                    Ed25519PrivateKey.generate().sign(DOMAIN + self.raw)):
            with self.assertRaises(ValueError):
                self.read(self.raw, sig)
        with self.assertRaises(ValueError):
            self.read(encode(dict(self.card, mirror=24040)), self.signature)

    def test_signed_inconsistencies(self):
        for field, value in [('network', 'main'), ('genesis', '0'*64), ('version', True),
                             ('height', 101), ('height', 102.0), ('block', 'b'*64),
                             ('source', 'f'*40), ('archive', 'a'*64), ('host', 'seed.test'),
                             ('host', '192.0.2.1'), ('peer', 25000), ('peer', False),
                             ('mirror', '25000'), ('mirror', 65536), ('peer', 80),
                             ('issued', True), ('expires', 701), ('expires', 100),
                             ('issued', 101), ('extra', 3)]:
            with self.subTest(field=field, value=value):
                self.reject_signed(encode(dict(self.card, **{field: value})))
        for key in self.card:
            self.reject_signed(encode({k: v for k, v in self.card.items() if k != key}))

    def test_noncanonical(self):
        for raw in (b'[]', b'\xff', self.raw+b' ', b' '*2049, b'['*1000 + b']'*1000,
                    b'{"peer":24000,'+self.raw[1:], self.raw[:-1]):
            self.reject_signed(raw)


if __name__ == '__main__':
    unittest.main()
