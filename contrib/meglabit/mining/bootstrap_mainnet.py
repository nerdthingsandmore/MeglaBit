"""Fetch a committed public beacon and invoke the offline, compiled verifier.

The node still verifies the proof independently on every startup. This helper
contains no wallet keys or RPC credentials and never changes the selected round.
"""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import time
import urllib.error
import urllib.request


def atomic(path, content, mode=0o644):
    pending = path.with_name(path.name+'.pending')
    with pending.open('xb') as output:
        output.write(content)
        output.flush()
        os.fchmod(output.fileno(), mode)
        os.fsync(output.fileno())
    os.replace(pending, path)


def run(profile_path, verifier, folder):
    profile = json.loads(profile_path.read_text())
    assert profile['schema'] == 'meglabit-mainnet-commitment-v2'
    assert re.fullmatch('[a-f0-9]{64}', profile['commitment_sha256'])
    assert re.fullmatch('[a-f0-9]{64}', profile['beacon_chain'])
    assert type(profile['beacon_round']) is int and profile['beacon_round'] > 0
    os.umask(0o077)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    proof = folder/'mainnet.proof'
    receipt = folder/'VERIFIED.json'
    if proof.exists() or receipt.exists():
        # Never adopt or overwrite an unverified partial state. For a completed
        # state, reverify its beacon with the current compiled production tool.
        prior = json.loads(receipt.read_text())
        assert sha256(proof.read_bytes()).hexdigest() == prior['proof_sha256']
        assert prior['commitment_sha256'] == profile['commitment_sha256']
    deadline = max(time.time(), profile['header_time'])+900
    while time.time() <= deadline:
        if time.time() < profile['header_time']:
            time.sleep(min(3, profile['header_time']-time.time()))
            continue
        for host in ('api.drand.sh', 'api2.drand.sh'):
            url = ('https://'+host+'/'+profile['beacon_chain']+'/public/'
                   +str(profile['beacon_round']))
            try:
                request = urllib.request.Request(url, headers={'User-Agent': 'MeglaBit-Bootstrap/1'})
                with urllib.request.urlopen(request, timeout=12) as response:
                    data = response.read(4097)
                if len(data) > 4096:
                    continue
                beacon = json.loads(data)
                assert beacon['round'] == profile['beacon_round']
                # Providers may add metadata. The verifier accepts exactly these
                # three unique fields and checks their sizes and BLS signature.
                canonical = {key: beacon[key] for key in ('round', 'signature', 'randomness')}
                raw = json.dumps(canonical, separators=(',', ':')).encode()+b'\n'
                candidate = folder/'beacon.candidate.json'
                atomic(candidate, raw, 0o600)
                output = folder/'proof.candidate'
                assert not output.exists()
                check = subprocess.run([str(verifier), str(candidate), str(output)],
                                       capture_output=True, text=True, timeout=120)
                if check.returncode:
                    # Verification failures never create the live proof.
                    assert not output.exists()
                    continue
                match = re.fullmatch('Verified proof and canonical genesis ([a-f0-9]{64})\n',
                                     check.stdout)
                assert match and output.stat().st_size == 128
                body = output.read_bytes()
                assert body[:8] == b'MBMN0002'
                assert body[8:40].hex() == profile['commitment_sha256']
                assert int.from_bytes(body[40:48], 'big') == profile['beacon_round']
                if proof.exists():
                    assert proof.read_bytes() == body
                    output.unlink()
                else:
                    os.replace(output, proof)
                atomic(folder/'beacon.json', raw)
                record = {'schema': 'meglabit-verified-mainnet-proof-v1',
                          'verified_utc': datetime.now(timezone.utc).isoformat(),
                          'commitment_sha256': profile['commitment_sha256'],
                          'round': profile['beacon_round'], 'genesis': match[1],
                          'proof_sha256': sha256(body).hexdigest()}
                atomic(receipt, (json.dumps(record, indent=2)+'\n').encode())
                identity = ('MEGB_MAINNET_GENESIS='+record['genesis']+'\n'
                            'MEGB_MAINNET_COMMITMENT='+profile['commitment_sha256']+'\n')
                atomic(folder/'gateway.identity', identity.encode())
                print('Verified committed beacon and canonical genesis '+record['genesis'], flush=True)
                return
            except (OSError, ValueError, AssertionError, KeyError, urllib.error.URLError):
                continue
        time.sleep(3)
    raise SystemExit('Committed beacon verification did not complete within the startup window')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--profile', type=Path, required=True)
    p.add_argument('--verifier', type=Path, required=True)
    p.add_argument('--state', type=Path, required=True)
    a = p.parse_args()
    run(a.profile, a.verifier, a.state)
