"""Follow a real test reward from the historical proof through two signed transfers."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'test/functional'))
from test_framework.blocktools import create_block, create_coinbase
from test_framework.key import ECKey
from test_framework.messages import CBlock, COutPoint, CTransaction, CTxIn, CTxOut
from test_framework.script import (CScript, OP_CHECKSIG, OP_DUP, OP_EQUALVERIFY, OP_HASH160,
                                   OP_RETURN, SIGHASH_ALL, SIGHASH_FORKID, SignatureHashForkId, hash160)

FIXTURES = ROOT/'test/fixtures/meglabit/quicknet'
REFERENCE = json.loads((FIXTURES/'rehearsal-v2.json').read_text())
RECORD = json.loads((FIXTURES/'api.drand.sh-34930100.json').read_text())
PROOF = (b'MBQR0002' + RECORD['round'].to_bytes(8, 'big')
         + bytes.fromhex(RECORD['signature']+RECORD['randomness']))
REWARD = 2_500_000_000
BITS = 0x1f0fffff


def pay(previous, key, destination, fee):
    previous.rehash()
    tx = CTransaction()
    tx.vin = [CTxIn(COutPoint(previous.sha256, 0), b'', 0xffffffff)]
    source = previous.vout[0]
    tx.vout = [CTxOut(source.nValue-fee, destination)]
    mode = SIGHASH_ALL | SIGHASH_FORKID
    digest = SignatureHashForkId(source.scriptPubKey, tx, 0, mode, source.nValue)
    tx.vin[0].scriptSig = CScript([key.sign_ecdsa(digest)+bytes([mode]), key.get_pubkey().get_bytes()])
    tx.rehash()
    return tx


def solve(block):
    block.hashMerkleRoot = block.calc_merkle_root()
    block.nNonce = 0
    assert block.nBits == BITS
    block.solve()
    assert block.is_valid()
    return block


def extend(parent, height, payment=None, fee=0):
    coinbase = create_coinbase(height, scriptPubKey=CScript([OP_RETURN]), nValue=REWARD+fee)
    # This profile enforces the minimal height prefix from the first reward.
    coinbase.vin[0].scriptSig = CScript([height, b'MEGB-replay'])
    coinbase.rehash()
    block = create_block(parent.sha256, coinbase, parent.nTime+300, txns=[payment] if payment else [])
    block.nBits = BITS
    block.nVersion = parent.nVersion
    return solve(block)


def encode(blocks):
    data = bytearray([len(blocks)])
    for block in blocks:
        raw = block.serialize()
        data.extend(len(raw).to_bytes(2, 'little')+raw)
    return bytes(data)


class Observer:
    def __init__(self, directory, executable, header):
        self.directory = directory
        self.executable = executable
        self.header = header
        self.base = directory/'replay-test-34930100'
        self.base.mkdir(parents=True, mode=0o700)
        self.proof = self.base/'quicknet.proof'
        self.proof.write_bytes(PROOF)
        self.calls = self.negative = 0

    def run(self, blocks=(), *, reject=None, raw=None, options=()):
        trace = self.directory/'trace'
        command = ['strace', '-f', '-qq', '-e', 'trace=network', '-e', 'signal=none', '-o', str(trace),
                   self.executable, '-datadir='+str(self.directory), *options]
        data = self.header+encode(blocks) if raw is None else raw
        result = subprocess.run(command, input=data, capture_output=True, timeout=30)
        self.calls += 1
        assert not trace.read_text().strip(), 'network call during replay'
        assert not list(self.base.rglob('.cookie')) and not list(self.base.rglob('wallet.dat'))
        if reject:
            if result.returncode != 1 or reject.encode() not in result.stderr:
                raise RuntimeError('Expected '+reject, result.returncode, result.stderr[-260:])
            self.negative += 1
            return
        if result.returncode:
            raise RuntimeError(result.returncode, result.stderr[-260:], result.stdout[-250:])
        assert 'Shutdown: done' in (self.base/'offline-v1/debug.log').read_text()
        lines = result.stdout.decode().splitlines()
        tips = [line.split() for line in lines if line.startswith('REPLAY_TIP ')]
        _, height, digest = tips[-1]
        assert len(tips) == 1+int(bool(blocks))
        assert int(height) == int(tips[0][1])+len(blocks)
        outputs = [line.split()[1:] for line in lines if line.startswith('REPLAY_OUTPUT ')]
        jobs = [line.split()[1] for line in lines if line.startswith('REPLAY_JOB ')]
        assert len(jobs) == int(int(height) == 0)
        return int(height), digest, outputs, jobs

    def check(self, chain, blocks=()):
        height, digest, outputs, _ = self.run(blocks)
        assert (height, digest) == (len(chain), chain[-1].hash)
        wanted = []
        for h, spent_at in ((1, 101), (101, 102), (102, 103)):
            if h <= height:
                tx = chain[h-1].vtx[-1]
                tx.rehash()
                wanted.append([str(h), tx.hash, 'spent' if height >= spent_at else 'available'])
        assert outputs[-len(wanted):] == wanted

    def inspect_disk(self, chain):
        # Compare the complete non-padded record stream with the exact submitted
        # bytes, independently of the daemon's reports about its state.
        folder = self.base/'offline-v1/blocks'
        path, = folder.glob('blk*.dat')
        digest = sha256()
        with path.open('rb') as stream:
            for expected in [bytes.fromhex(REFERENCE['serialized']), *(b.serialize() for b in chain)]:
                header = stream.read(8)
                assert header == b'MBR1'+len(expected).to_bytes(4, 'little')
                raw = stream.read(len(expected))
                assert raw == expected
                digest.update(header+raw)
            while tail := stream.read(65536):
                assert not tail.strip(b'\0')
        return digest.hexdigest()


def trial(tmp, executable):
    start = time.monotonic()
    keys = [ECKey() for _ in range(3)]
    for key in keys:
        key.generate()
    ids = [hash160(key.get_pubkey().get_bytes()) for key in keys]
    scripts = [CScript([OP_DUP, OP_HASH160, x, OP_EQUALVERIFY, OP_CHECKSIG]) for x in ids]
    header = b''.join(ids)
    nodes = [Observer(tmp/str(i), executable, header) for i in range(3)]
    a, b, offline = nodes
    a.proof.unlink()
    a.run(reject='Missing regular')
    a.proof.write_bytes(PROOF[:-1])
    a.run(reject='proof length')
    a.proof.write_bytes(PROOF)
    for flag in ('-server=1', '-listen=1', '-regtest', '-conf=other'):
        a.run(reject='Usage', options=[flag])
    assert not (a.base/'offline-v1').exists()
    jobs, timings = [], []
    for node in nodes:
        assert not (node.base/'offline-v1').exists()
        before = time.monotonic()
        height, digest, outputs, job = node.run()
        timings.append(round(time.monotonic()-before, 4))
        assert (height, digest, outputs) == (0, REFERENCE['block_hash'], [])
        jobs.append(job[0])
    assert len(set(jobs)) == 1
    a.run(raw=header+b'\x01\x80\x00', reject='short input')
    a.run(raw=header+b'\x00extra', reject='trailing input')
    a.run(raw=header+b'\x67', reject='too many blocks')
    a.run(raw=header+b'\x01\xff\xff', reject='block length')
    a.run(raw=ids[0]*3+b'\x00', reject='reused destination')

    first = CBlock()
    first.deserialize(BytesIO(bytes.fromhex(jobs[0])))
    assert first.serialize().hex() == jobs[0] and first.nNonce == 0 and first.nBits == BITS
    assert first.nTime == REFERENCE['timestamp']+300
    assert first.hashPrevBlock == int(REFERENCE['block_hash'], 16)
    reward, = first.vtx
    assert reward.vin[0].prevout.hash == 0 and reward.vin[0].prevout.n == 0xffffffff
    assert reward.vout[0].scriptPubKey == scripts[0] and reward.vout[0].nValue == REWARD
    assert all(out.nValue == 0 and out.scriptPubKey.startswith(b'\x6a') for out in reward.vout[1:])
    print('PASS three matching jobs before block one, proof and local input checks', flush=True)

    high = deepcopy(first)
    high.vtx[0].vout[0].nValue += 1
    high.vtx[0].rehash()
    a.run([solve(high)], reject='bad-cb-amount')
    assert a.run()[3] == [jobs[0]]
    chain = [solve(first)]
    # Corrupt the framing of the second record. Even the valid first record
    # must not reach validation before the entire input has been decoded.
    payload = encode(chain)[1:]
    a.run(raw=header+b'\x02'+payload+b'\x59\x00', reject='short input')
    assert a.run()[3] == [jobs[0]]
    a.check(chain, chain)
    b.check(chain, chain)
    offline.check(chain, chain)
    a.run(chain, reject='wrong parent')
    obsolete = extend(first, 2)
    obsolete.nVersion = 1
    a.run([solve(obsolete)], reject='bad-version(0x00000001)')
    nonminimal = extend(first, 2)
    nonminimal.vtx[0].vin[0].scriptSig = CScript([b'\x02', b'MEGB-replay'])
    nonminimal.vtx[0].rehash()
    a.run([solve(nonminimal)], reject='bad-cb-height')
    a.check(chain)
    print('PASS excessive reward, stale work, old version and invalid coinbase height rejected', flush=True)

    payment = pay(reward, keys[0], scripts[1], 1200)
    for h in range(2, 100):
        chain.append(extend(chain[-1], h))
    for node in (a, b):
        node.check(chain, chain[1:])
    early = extend(chain[-1], 100, payment, 1200)
    a.run([early], reject='bad-txns-premature-spend-of-coinbase')
    a.check(chain)
    chain.append(extend(chain[-1], 100))
    a.check(chain, chain[-1:])
    b.check(chain, chain[-1:])
    invalid = pay(reward, keys[2], scripts[1], 1200)
    a.run([extend(chain[-1], 101, invalid, 1200)], reject='blk-bad-inputs')
    a.check(chain)
    print('PASS immature spend at 100 and wrong signing key at 101 rejected without changing the tip', flush=True)

    chain.append(extend(chain[-1], 101, payment, 1200))
    for node in (a, b):
        node.check(chain, chain[-1:])
    duplicate = pay(reward, keys[0], scripts[2], 1500)
    a.run([extend(chain[-1], 102, duplicate, 1500)], reject='bad-txns-inputs-missingorspent')
    a.check(chain)
    spend = pay(payment, keys[1], scripts[2], 1500)
    chain.append(extend(chain[-1], 102, spend, 1500))
    for node in (a, b):
        node.check(chain, chain[-1:])
    assert spend.vout[0].nValue == REWARD-1200-1500
    print('PASS signed payment at 101, double spend rejected and recipient transfer confirmed at 102', flush=True)

    offline.check(chain[:1])
    offline.check(chain, chain[1:])
    records = set()
    for node in nodes:
        node.proof.unlink()
        node.run(reject='Missing regular')
        node.proof.write_bytes(PROOF[:8]+(RECORD['round']-1).to_bytes(8, 'big')+PROOF[16:])
        node.run(reject='profile or round')
        node.proof.write_bytes(PROOF)
        node.run(raw=ids[1]+ids[0]+ids[2]+b'\0', reject='payment destination or amount')
        node.check(chain)
        records.add(node.inspect_disk(chain))
    assert len(records) == 1
    print('PASS delayed copy recovered 101 blocks, all three reopened with 103 identical block records', flush=True)
    assert sum(n.negative for n in nodes) == 28
    return dict(genesis=REFERENCE['block_hash'], first=first.hash, reward=reward.hash, payment=payment.hash,
                spend=spend.hash, tip=chain[-1].hash, height=len(chain), subsidy=REWARD, fees=[1200, 1500],
                final_amount=spend.vout[0].nValue, jobs=len(jobs), catchup=len(chain)-1, historical=True,
                nodes=len(nodes), starts=sum(n.calls for n in nodes), withheld=sum(n.negative for n in nodes),
                records=records.pop(), job_seconds=timings, network_calls=0, hardware=False,
                external=False, seconds=round(time.monotonic()-start, 3))


if __name__ == '__main__':
    if (not __debug__ or os.geteuid() == 0 or socket.if_nameindex() != [(1, 'lo')] or len(sys.argv) > 2):
        sys.exit('Use a non-root loopback-only network namespace and enable assertions')
    binary = Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else ROOT/'build/megb-dev/src/meglabit-replaytest'
    with tempfile.TemporaryDirectory(dir='/dev/shm') as folder:
        print('REPLAY', json.dumps(trial(Path(folder), binary), sort_keys=True))
