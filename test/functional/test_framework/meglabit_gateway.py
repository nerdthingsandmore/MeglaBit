"""Disposable Stratum V1 test fixture. Only the MeglaBit regtest genesis is accepted."""
from contextlib import contextmanager, ExitStack
from fractions import Fraction
import json
import re
import secrets
import socket
import sqlite3
import struct

from .blocktools import create_block, create_coinbase
from .messages import CTransaction, FromHex, ToHex, hash256
from .script import CScript, OP_0

GENESIS = '7a6e4d7e0a7c97071c2ca945dc5a9be1e8f476171eabdd819b2af84ba1636c39'
TARGET = 0x7fffff << 232
UNIT = 0xffff << 208
# Only for the on-demand test chain. Both share targets are easier than the block target.
DIFFICULTIES = (5 / 2**34, 7 / 2**34)
WORKER = 'fixture'


def share_target(difficulty):
    assert difficulty in DIFFICULTIES
    return int(UNIT / Fraction(difficulty))


def branches(txs):
    # The first leaf is the variable coinbase. Only its siblings are transmitted.
    leaves = [None] + [hash256(tx.serialize()) for tx in txs]
    result = []
    while len(leaves) > 1:
        result.append(leaves[1].hex())
        if len(leaves) % 2:
            leaves.append(leaves[-1])
        leaves = [None] + [hash256(leaves[i] + leaves[i+1]) for i in range(2, len(leaves), 2)]
    return result


class Job:
    def __init__(self, node, script, session, difficulty):
        assert node.getblockchaininfo()['chain'] == 'regtest' and node.getblockhash(0) == GENESIS
        raw = node.getblocktemplate()
        assert raw['previousblockhash'] == node.getbestblockhash()
        assert raw['bits'] == '207fffff' and int(raw['target'], 16) == TARGET
        assert 1 <= raw['height'] <= 120
        assert raw['coinbasevalue'] == 2500000000 + sum(tx['fee'] for tx in raw['transactions'])
        self.raw = raw
        self.identifier = secrets.token_hex(8)
        self.session = session
        self.difficulty = difficulty
        self.txs = [FromHex(CTransaction(), tx['data']) for tx in raw['transactions']]
        for tx in self.txs:
            tx.rehash()
        self.txs.sort(key=lambda tx: tx.hash)
        reward = create_coinbase(raw['height'], scriptPubKey=script, nValue=raw['coinbasevalue'])
        marker = secrets.token_bytes(8)
        reward.vin[0].scriptSig = CScript([raw['height'], OP_0, b'MEGB-test', marker])
        self.before, self.after = reward.serialize().split(marker)

    def notify(self):
        t = self.raw
        prev = t['previousblockhash']
        words = [prev[i:i+8] for i in range(0, 64, 8)]
        return [self.identifier, ''.join(reversed(words)), self.before.hex(), self.after.hex(),
                branches(self.txs), f"{t['version']:08x}", t['bits'], f"{t['curtime']:08x}", True]

    def block(self, extra, nonce):
        coinbase = FromHex(CTransaction(), (self.before + bytes.fromhex(self.session+extra) + self.after).hex())
        coinbase.rehash()
        t = self.raw
        block = create_block(t['previousblockhash'], coinbase, t['curtime'], txns=self.txs)
        block.nVersion, block.nBits, block.nNonce = t['version'], int(t['bits'], 16), int(nonce, 16)
        block.rehash()
        return block


def sample(notice, extra1, difficulty, outcome):
    """Construct the worker header from the wire message, without using the server's job."""
    job, prev, first, last, path, version, bits, stamp, clean = notice
    assert clean and bits == '207fffff'
    extra2 = '00000001'
    merkle = hash256(bytes.fromhex(first + extra1 + extra2 + last))
    for sibling in path:
        merkle = hash256(merkle + bytes.fromhex(sibling))
    # Stratum sends the preceding block ID in reversed 32-bit word order.
    previous = b''.join(bytes.fromhex(prev[i:i+8])[::-1] for i in range(0, 64, 8))
    header = (struct.pack('<I', int(version, 16)) + previous + merkle
              + struct.pack('<II', int(stamp, 16), int(bits, 16)))
    assert len(header) == 76
    for nonce in range(1024):
        digest = hash256(header + struct.pack('<I', nonce))
        value = int.from_bytes(digest, 'little')
        result = 'block' if value <= TARGET else 'share' if value <= share_target(difficulty) else 'low'
        if outcome == result:
            return [WORKER, job, extra2, stamp, f'{nonce:08x}'], digest[::-1].hex()
    raise AssertionError('No test sample in bounded regtest fixture')


def frame(stream, **message):
    stream.write(json.dumps(message, separators=(',', ':'), allow_nan=False).encode()+b'\n')
    stream.flush()


def receive(stream):
    data = stream.readline(8193)
    if len(data) > 8192 or not data.endswith(b'\n'):
        raise ValueError('invalid frame')
    return json.loads(data)


def reconcile(db, node):
    """Recompute canonical credits. A lost reply must never create a second credit."""
    height = node.getblockcount()
    with db:
        for block, h in db.execute('SELECT block,height FROM credits').fetchall():
            if db.execute('SELECT 1 FROM submissions WHERE block=? AND raw IS NOT NULL', (block,)).fetchone():
                # Only two agreeing observers can resolve an interrupted submission.
                continue
            canonical = h <= height and node.getblockhash(h) == block
            state = 'orphan' if not canonical else 'mature' if height-h >= 100 else 'immature'
            db.execute('UPDATE credits SET state=? WHERE block=?', (state, block))
    return db.execute('SELECT height,value,state FROM credits ORDER BY height,block').fetchall()


class Session:
    def __init__(self, stream, node, db, script, secret):
        self.stream, self.node, self.db, self.script, self.secret = stream, node, db, script, secret
        self.session = secrets.token_hex(4)
        self.subscribed = self.authorized = False
        self.job = None

    def refresh(self, difficulty):
        assert self.authorized
        self.job = Job(self.node, self.script, self.session, difficulty)
        frame(self.stream, id=None, method='mining.set_difficulty', params=[difficulty])
        frame(self.stream, id=None, method='mining.notify', params=self.job.notify())

    def submit(self, params):
        if not self.authorized:
            return 24
        if len(params) != 5 or not all(isinstance(v, str) for v in params):
            return 20
        worker, job, extra, stamp, nonce = params
        if worker != WORKER:
            return 24
        if not self.job or job != self.job.identifier:
            return 21
        if not all(re.fullmatch('[a-fA-F0-9]{8}', x) for x in (extra, stamp, nonce)):
            return 20
        if int(stamp, 16) != self.job.raw['curtime']:
            return 20
        block = self.job.block(extra, nonce)
        if self.db.execute('SELECT 1 FROM shares WHERE hash=?', (block.hash,)).fetchone():
            return 22
        if self.node.getbestblockhash() != self.job.raw['previousblockhash']:
            return 21
        if block.sha256 > share_target(self.job.difficulty):
            return 23
        candidate = block.sha256 <= TARGET
        if candidate:
            encoded = ToHex(block)
            assert self.node.getblocktemplate({'mode': 'proposal', 'data': encoded}) is None
        with self.db:
            self.db.execute('INSERT INTO shares VALUES(?,?)', (block.hash, int(candidate)))
            if candidate:
                self.db.execute("INSERT INTO credits VALUES(?,?,?,?,'pending')",
                                (block.hash, self.job.raw['height'], block.vtx[0].hash,
                                 self.job.raw['coinbasevalue']))
                # Commit the exact bytes with the share, before talking to the node.
                self.db.execute("INSERT INTO submissions VALUES(?,?,'queued')", (block.hash, encoded))
        if candidate:
            reply = self.node.submitblock(encoded)
            if reply is not None:
                raise RuntimeError('Unconfirmed submission requires reconciliation')
            with self.db:
                self.db.execute("""UPDATE submissions SET raw=NULL, result='sent'
                                   WHERE block=? AND result='queued'""", (block.hash,))
        return 0

    def handle(self, lose_reply=False):
        request = receive(self.stream)
        method, params = request['method'], request['params']
        result, code = False, 0
        if method == 'mining.subscribe' and not self.subscribed:
            self.subscribed = True
            result = [[['mining.set_difficulty', self.session], ['mining.notify', self.session]],
                      self.session, 4]
        elif not self.subscribed:
            code = 25
        elif method == 'mining.authorize':
            self.authorized = params == [WORKER, self.secret]
            result = self.authorized
            if not result:
                self.job = None
                code = 24
        elif method == 'mining.submit':
            code = self.submit(params)
            result = not code
        else:
            code = 20
        if not lose_reply:
            frame(self.stream, id=request['id'], result=result, error=[code, 'fixture', None] if code else None)


class Client:
    def __init__(self, stream, server):
        self.stream, self.server = stream, server
        self.counter = 0

    def call(self, method, params, expect=0, lose_reply=False):
        self.counter += 1
        frame(self.stream, id=self.counter, method='mining.'+method, params=params)
        self.server.handle(lose_reply)
        if lose_reply:
            return
        reply = receive(self.stream)
        assert reply['id'] == self.counter
        if expect:
            assert reply['error'][0] == expect and reply['result'] is False, reply
        else:
            assert reply['error'] is None and reply['result'], reply
        return reply['result']

    def job(self, difficulty):
        self.server.refresh(difficulty)
        update = receive(self.stream)
        notice = receive(self.stream)
        assert update['method'] == 'mining.set_difficulty' and update['params'] == [difficulty]
        assert notice['method'] == 'mining.notify'
        return notice['params']


@contextmanager
def connection(node, script, path):
    """One short-lived local connection. Nothing accepts external traffic."""
    assert __debug__ and socket.if_nameindex() == [(1, 'lo')]
    with ExitStack() as stack:
        db = sqlite3.connect(path)
        stack.callback(db.close)
        db.executescript("""
            CREATE TABLE IF NOT EXISTS shares(hash TEXT PRIMARY KEY, candidate INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS credits(block TEXT PRIMARY KEY,height INTEGER NOT NULL,
              coinbase TEXT NOT NULL,value INTEGER NOT NULL,state TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS submissions(block TEXT PRIMARY KEY, raw TEXT, result TEXT NOT NULL,
              CHECK(result IN ('queued','sent','observed','superseded')),
              CHECK((result='queued') = (raw IS NOT NULL)));
        """)
        listener = stack.enter_context(socket.socket())
        listener.bind(('127.0.0.1', 0))
        listener.settimeout(5)
        listener.listen(1)
        worker = stack.enter_context(socket.create_connection(listener.getsockname(), timeout=5))
        peer = stack.enter_context(listener.accept()[0])
        listener.close()
        peer.settimeout(5)
        peer.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        secret = secrets.token_hex(16)
        server = Session(stack.enter_context(peer.makefile('rwb')), node, db, script, secret)
        client = Client(stack.enter_context(worker.makefile('rwb')), server)
        client.call('authorize', [WORKER, secret], expect=25)
        _, extra1, size = client.call('subscribe', ['private-trial'])
        assert len(extra1) == 8 and size == 4
        client.call('authorize', [WORKER, 'invalid'], expect=24)
        client.call('submit', [], expect=24)
        client.call('authorize', [WORKER, secret])
        yield client, extra1, db
