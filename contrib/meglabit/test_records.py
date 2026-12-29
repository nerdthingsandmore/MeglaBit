"""Create a disposable private test fixture, test rejection paths and retain only public records."""
import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import sys
import tempfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

sys.path.insert(0, str(Path(__file__).resolve().parent))
from beacon import FIXTURES, load
from check_records import (DOMAIN, PROGRAM, check, commitment, digest, encode, envelope,
                           evidence, manifest, program)


def make_fixture(private):
    # Use the archived result as the producer's input. The checker must derive it anew.
    inputs = commitment()
    key = private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    release = manifest(inputs, digest(key))
    signature = envelope(key, private.sign(DOMAIN+release))
    genesis = evidence(inputs, release, load(FIXTURES/'api.drand.sh-info.json'),
                       load(FIXTURES/'api.drand.sh-34930100.json'), load(FIXTURES/'rehearsal-v2.json'))
    records = {'commitment.json': inputs, 'manifest.json': release,
               'signature.json': signature, 'genesis.json': genesis}
    return records, key


def change(raw, field, value):
    obj = json.loads(raw)
    target = obj
    *parents, last = field.split('.')
    for name in parents:
        target = target[name]
    target[last] = value
    return encode(obj)


def run(original, output):
    data = program(original)
    private = Ed25519PrivateKey.generate()
    records, key = make_fixture(private)
    second, key2 = make_fixture(Ed25519PrivateKey.generate())
    assert second['commitment.json'] == records['commitment.json'] and key != key2
    fingerprint = digest(key)
    rejected = []
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        binary = base/PROGRAM
        binary.write_bytes(data)
        binary.chmod(0o600)
        folder = base/'records'
        folder.mkdir()
        for name, raw in records.items():
            (folder/name).write_bytes(raw)
        reference = check(folder, binary, fingerprint)
        print('PASS exact exercise, detached signature, software digest and full proof reconstruction')

        @contextmanager
        def replacement(what, payload):
            path = folder/(what+'.json')
            before = path.read_bytes()
            try:
                path.write_bytes(payload)
                yield
            finally:
                path.write_bytes(before)

        def reject(case, reason=None, trust=fingerprint, candidate=binary):
            try:
                check(folder, candidate, trust)
            except (ValueError, OSError) as error:
                if reason and str(error) != reason:
                    raise
                rejected.append(case)
                print('HOLD', case)
            else:
                raise AssertionError('Accepted '+case)

        reject('wrong-fingerprint', 'Untrusted test key', trust=digest(key2))
        reject('no-fingerprint', 'Expected a separate test fingerprint', trust='')
        signed = records['signature.json']
        release = records['manifest.json']
        for case, payload in [
            ('key-from-other-trial', second['signature.json']),
            ('empty-signature', change(signed, 'signature', '')),
            ('wrong-scheme', change(signed, 'scheme', 'other')),
            ('wrong-envelope-fingerprint', change(signed, 'fingerprint', digest(key2))),
            ('duplicate-key', b'{"scheme":"Ed25519",'+signed[1:]),
            ('noncanonical', signed+b' '), ('oversized', b' '*2049),
            ('wrong-purpose', envelope(key, private.sign(release))),
            ('invalid-signature', envelope(key, bytes(64))),
        ]:
            with replacement('signature', payload):
                reject(case)

        inputs = records['commitment.json']
        for field, value in [('beacon.round', 30000000), ('genesis.bits', '207fffff'),
                             ('genesis.timestamp', 1), ('genesis.subsidy', '1'),
                             ('genesis.nonces_per_counter', 255), ('format', True),
                             ('artifact_sha256', digest(data)), ('result', 'unexpected')]:
            with replacement('commitment', change(inputs, field, value)):
                reject('commitment-'+field, 'Unexpected commitment')

        with replacement('manifest', release+b' '):
            reject('unsigned-modification', 'Invalid manifest signature')
        for field, value in [('profile', 'production'), ('commitment_sha256', 'a'*64),
                             ('artifact.filename', '../'+PROGRAM), ('artifact.bytes', len(data)-1),
                             ('artifact.sha256', '0'*64), ('source', 'f'*40),
                             ('distribution', 'public'), ('fingerprint', digest(key2))]:
            candidate = change(release, field, value)
            with replacement('manifest', candidate), replacement(
                    'signature', envelope(key, private.sign(DOMAIN+candidate))):
                reject('signed-wrong-'+field, 'Unexpected manifest')
        del private

        for name, wrong in [('truncated', data[:-1]), ('altered', data[:-1]+bytes([data[-1]^1])),
                            ('trailing', data+b'x')]:
            binary.write_bytes(wrong)
            reject('program-'+name)
        binary.write_bytes(data)
        renamed = base/'other'
        renamed.write_bytes(data)
        reject('renamed-program', 'Program mismatch', candidate=renamed)
        binary.unlink()
        binary.symlink_to(renamed)
        reject('linked-program')
        binary.unlink()
        binary.write_bytes(data)

        extra = folder/'other'
        extra.touch()
        reject('unknown-file', 'Unexpected record set')
        extra.unlink()
        for name in records:
            path = folder/name
            path.rename(base/name)
            reject('missing-'+name, 'Unexpected record set')
            path.symlink_to(base/name)
            reject('linked-'+name)
            path.unlink()
            (base/name).rename(path)

        raw = records['genesis.json']
        with replacement('genesis', second['genesis.json']):
            reject('genesis-from-other-trial', 'Unrelated genesis record')
        for field, value in [('commitment_sha256', 'f'*64), ('info.period', 4),
                             ('proof.round', 34930099), ('proof.randomness', '0'*64),
                             ('proof.signature', '0'*96), ('result.counter', 24),
                             ('result.nonce', 203), ('result.block_hash', 'a'*64),
                             ('result.serialized', '00'), ('header', '00'),
                             ('independent_witnesses', ['unverified'])]:
            with replacement('genesis', change(raw, field, value)):
                reject('evidence-'+field)
        stale = load(FIXTURES/'api.drand.sh-30000000.json')
        stale['round'] = 34930100
        with replacement('genesis', change(raw, 'proof', stale)):
            reject('other-round-signature-with-consistent-randomness', 'invalid signature')
        assert len(rejected) == len(set(rejected))
        assert check(folder, binary, fingerprint) == reference
        print('PASS restored original inputs after', len(rejected), 'expected holds')
        output.mkdir(mode=0o700)
        (output/'records').mkdir()
        for name, content in records.items():
            (output/'records'/name).write_bytes(content)
        (output/'test-fingerprint.txt').write_text(fingerprint+'\n')
        (output/'receipt.json').write_text(json.dumps(reference, sort_keys=True)+'\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('program', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error('Enable assertions')
    run(args.program, args.output)
