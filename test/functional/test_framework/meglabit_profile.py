"""Contract for the unselectable MeglaBit testnet fixture. Never a node config."""

from hashlib import sha256
import json
from pathlib import Path
import re
import unittest


DRAFT = Path(__file__).resolve().parents[3] / "src/test/data/meglabit_testnet_draft.json"


def unique_fields(pairs):
    obj = dict(pairs)
    if len(pairs) != len(obj):
        raise ValueError("duplicate profile field")
    return obj


def section(obj, fixed, variable=()):
    # Exact types matter here, as True and 1.0 both compare equal to 1.
    if type(obj) is not dict or set(obj) != set(fixed).union(variable):
        raise ValueError("unexpected profile fields")
    for name, value in fixed.items():
        if type(obj[name]) is not type(value) or obj[name] != value:
            raise ValueError(f"unexpected draft value for {name}")


def distinct_numbers(obj, keys, low, high):
    values = [obj[k] for k in keys]
    if any(type(v) is not int or not low <= v <= high for v in values) or len(set(values)) != len(keys):
        raise ValueError("invalid or reused numeric identifier")


def parse_draft(text):
    draft = json.loads(text, object_pairs_hook=unique_fields)
    section(draft, {
        "schema": 1, "status": "private-draft", "network": "meglabittest",
        "project": "MeglaBit", "ticker": "MEGB", "data_directory": "meglabit-test-v1",
    }, ("disk_magic_hex", "connections", "encoding", "consensus"))
    conn = draft["connections"]
    ports = ("p2p_tcp", "rpc_tcp", "onion_tcp")
    section(conn, {"dns_seeds": [], "fixed_seeds": []}, (*ports, "p2p_magic_hex"))
    distinct_numbers(conn, ports, 1024, 65535)
    encoding = draft["encoding"]
    section(encoding, {"cashaddr_prefix": "meglabittest", "display_decimals": 8}, ("legacy_versions",))
    versions = encoding["legacy_versions"]
    single = ("p2pkh", "p2sh", "wif")
    section(versions, {}, (*single, "xpub_hex", "xpriv_hex"))
    distinct_numbers(versions, single, 0, 255)
    # Native tests additionally compare against every compiled chain and base configuration.
    fields = [draft["disk_magic_hex"], conn["p2p_magic_hex"], versions["xpub_hex"], versions["xpriv_hex"]]
    if any(type(v) is not str or not re.fullmatch("[0-9a-f]{8}", v) for v in fields):
        raise ValueError("expected four bytes in lowercase hex")
    if len(set(fields)) != len(fields) or set(fields) & {"00000000", "4d425231", "6d627231"}:
        raise ValueError("reserved or reused identifier")
    # Keep money in canonical decimal strings. Never infer missing settings from regtest.
    section(draft["consensus"], {
        "pow_algorithm": "sha256d", "target_spacing_seconds": 300, "base_units_per_megb": "100000000",
        "money_range_limit_atomic": "2100000000000000", "initial_subsidy_atomic": "2500000000",
        "first_reward_height": 1, "halving_interval": 420000, "first_reduction_height": 420001,
        "genesis_subsidy_atomic": "0", "asert_anchor_height": 1, "genesis_hash_hex": None,
        "genesis_bits_hex": None, "block1_bits_hex": None, "pow_limit_hex": None,
        "asert_half_life_seconds": None, "activation_spec_digest_sha256": None,
    })
    return draft


# A review pin for this private input only. A new network needs its own record.
DRAFT_SHA256 = "60fdf64cbc4108ae7303b1a4f52d0b6b860e2f071451026fffea5d1287bdf33e"


def pinned_draft(raw):
    if sha256(raw).hexdigest() != DRAFT_SHA256:
        raise ValueError("private profile changed")
    return parse_draft(raw.decode('utf-8'))


def load_draft():
    return pinned_draft(DRAFT.read_bytes())


class TestPrivateProfile(unittest.TestCase):
    def test_canonical(self):
        self.assertEqual(load_draft()["status"], "private-draft")

    def test_pinned_identifiers(self):
        raw = DRAFT.read_bytes()
        # Distinct and well-formed, but outside this exact review copy.
        for old, new in [(b'39444', b'40444'), (b'39443', b'40443'), (b'39445', b'40445'),
                         (b'4d454754', b'4d454755'), (b'6d656774', b'6d656775'),
                         (b'66,', b'67,'), (b'126,', b'127,'), (b'194,', b'195,'),
                         (b'043688cf', b'043688ce'), (b'04368494', b'04368495')]:
            self.assertEqual(raw.count(old), 1)
            changed = raw.replace(old, new)
            self.assertNotEqual(parse_draft(changed), load_draft())
            with self.assertRaisesRegex(ValueError, 'private profile changed'):
                pinned_draft(changed)

    def test_shape(self):
        raw = DRAFT.read_text(encoding="utf-8")
        for bad in (raw.replace('"schema":', '"schema": 1, "schema":'),
                    raw.replace('"p2pkh":', '"p2pkh": 1, "p2pkh":'),
                    raw.replace('"rpc_tcp"', '"rpcPort"'), raw[:-3]):
            with self.assertRaises(ValueError):
                parse_draft(bad)

    def test_reject_changes(self):
        original = load_draft()
        conn = original["connections"]
        versions = original["encoding"]["legacy_versions"]
        invalid = {
            "schema": [True, 1.0, 2], "status": ["approved", "public"], "network": ["test", "regtest"],
            "data_directory": ["../regtest", "offline-v1"], "extra": [False],
            "connections.fixed_seeds": [["peer"]], "connections.dns_seeds": [["seed.invalid"]],
            "connections.rpc_tcp": [conn["p2p_tcp"], 0, 65536, 1023, False, "39443"],
            "connections.p2p_magic_hex": [original["disk_magic_hex"], "6d627231", "00000000", "zz", None],
            "disk_magic_hex": ["1234567", "123456789", "AABBCCDD", 42],
            "encoding.cashaddr_prefix": ["meglabitreg", "meglabit", "meglabittest:"],
            "encoding.legacy_versions.wif": [-1, 256, versions["p2sh"], True],
            "encoding.legacy_versions.xpub_hex": [versions["xpriv_hex"], "00"],
            "consensus.initial_subsidy_atomic": [2500000000, "02500000000", "2.5e9"],
            "consensus.first_reward_height": [True, 0, 1.0],
        }
        for k, value in original["consensus"].items():
            if value is None:
                invalid["consensus." + k] = [0, "207fffff", "0" * 64]
        for path, values in invalid.items():
            *parents, key = path.split(".")
            for value in values:
                with self.subTest(field=path, value=value):
                    draft = load_draft()
                    obj = draft
                    for k in parents:
                        obj = obj[k]
                    obj[key] = value
                    with self.assertRaises(ValueError):
                        parse_draft(json.dumps(draft))


if __name__ == "__main__":
    unittest.main()
