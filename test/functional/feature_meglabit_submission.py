#!/usr/bin/env python3
"""Kill a disposable worker gateway on each side of the block submission RPC."""
from contextlib import closing
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys

from test_framework.meglabit_gateway import connection, DIFFICULTIES, reconcile, sample
from test_framework.meglabit_settlement import Hold, Receipt, Terms, units
from test_framework.meglabit_submission import recover_submission
from test_framework.script import CScript
from test_framework.test_framework import BitcoinTestFramework, SkipTest
from test_framework.util import (assert_equal, connect_nodes, disconnect_nodes,
                                 get_rpc_proxy, rpc_url, wait_until)


def isolated():
    return __debug__ and os.geteuid() != 0 and socket.if_nameindex() == [(1, 'lo')]


def interrupted_worker(stage, directory, chain, port, ledger, recipient):
    if not isolated() or stage not in ('before', 'after'):
        raise RuntimeError('Private regtest only')
    node = get_rpc_proxy(rpc_url(directory, chain, '127.0.0.1', int(port)), 0, timeout=10)

    class Interrupt:
        def __getattr__(self, name):
            return getattr(node, name)

        def submitblock(self, raw):
            if stage == 'before':
                os._exit(71)
            assert_equal(node.submitblock(raw), None)
            os._exit(72)

    with connection(Interrupt(), CScript(bytes.fromhex(recipient)), ledger) as (client, session, _):
        diff = DIFFICULTIES[0]
        request, digest = sample(client.job(diff), session, diff, 'block')
        print(digest, flush=True)
        client.call('submit', request)
    raise AssertionError('Gateway was not interrupted')


class CountSubmissions:
    def __init__(self, node):
        self.node = node
        self.sent = []

    def __getattr__(self, name):
        return getattr(self.node, name)

    def submitblock(self, raw):
        self.sent.append(raw)
        return self.node.submitblock(raw)


def held(reason, fn, *args):
    try:
        fn(*args)
    except Hold as exc:
        assert_equal(str(exc), reason)
        return
    raise AssertionError('Missing hold for '+reason)


class SubmissionTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 3
        self.setup_clean_chain = True
        self.supports_cli = True
        self.bind_to_localhost_only = False
        self.extra_args = [['-bind=127.0.0.1', '-rpcbind=127.0.0.1', '-rpcallowip=127.0.0.1',
                            '-connect=0', '-discover=0', '-dnsseed=0'] for _ in range(3)]
        for options in self.extra_args[:2]:
            options.append('-disablewallet')

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()
        if (not isolated() or self.options.trace_rpc or self.options.nocleanup or self.options.noshutdown):
            raise SkipTest('Private loopback trial only with cleanup and no RPC traces')

    def setup_network(self):
        self.setup_nodes()
        connect_nodes(self.nodes[0], self.nodes[1])
        connect_nodes(self.nodes[1], self.nodes[2])
        self.sync_blocks(wait=.05)

    def run_test(self):
        server, verifier, owner = self.nodes
        counter = CountSubmissions(server)
        nodes = (counter, verifier)
        dest, other = owner.getnewaddress(), owner.getnewaddress()
        script = CScript(bytes.fromhex(owner.getaddressinfo(dest)['scriptPubKey']))
        alternate = CScript(bytes.fromhex(owner.getaddressinfo(other)['scriptPubKey']))
        path = Path(self.options.tmpdir) / 'interrupted.sqlite'
        subsidy = 2500000000

        def crash(stage, expected_height):
            child = subprocess.run([sys.executable, '-B', str(Path(__file__).resolve()), '--worker',
                                    stage, server.datadir, server.chain, str(server.rpc_port), str(path),
                                    script.hex()], capture_output=True, text=True, timeout=25)
            assert_equal(child.returncode, 71 if stage == 'before' else 72)
            digest = child.stdout.strip()
            assert len(bytes.fromhex(digest)) == 32
            with closing(sqlite3.connect(path)) as db:
                assert_equal(db.execute('PRAGMA integrity_check').fetchone(), ('ok',))
                assert_equal(db.execute('SELECT state,height FROM credits WHERE block=?',
                                        (digest,)).fetchone(), ('pending', expected_height))
                assert_equal(db.execute("SELECT count(*) FROM submissions WHERE result='queued'").fetchone(), (1,))
                assert_equal(reconcile(db, server)[-1], (expected_height, subsidy, 'pending'))
                check = Receipt(db, digest, (server, verifier), script.hex(), (dest, other, dest), Terms())
                held('missing block credit', check.evidence)
            return digest

        # An exit after commit and before delivery must preserve a single candidate.
        first = crash('before', 1)
        self.restart_node(0)
        connect_nodes(server, verifier)
        wait_until(lambda: server.getconnectioncount() == 1)
        self.sync_blocks(wait=.05)
        assert_equal(server.getblockcount(), 0)
        with closing(sqlite3.connect(path)) as db:
            raw, = db.execute('SELECT raw FROM submissions WHERE block=?', (first,)).fetchone()
            held('same observer', recover_submission, db, (server, server), first, script)
            held('missing candidate', recover_submission, db, nodes, '0'*64, script)
            held('wrong reward', recover_submission, db, nodes, first, alternate)
            with db:
                db.execute("UPDATE submissions SET raw=? WHERE block=?", (raw[:160], first))
            held('invalid block encoding', recover_submission, db, nodes, first, script)
            with db:
                db.execute("UPDATE submissions SET raw=? WHERE block=?", (raw+'00', first))
            held('changed candidate', recover_submission, db, nodes, first, script)
            with db:
                db.execute('UPDATE submissions SET raw=? WHERE block=?', (raw, first))
            assert not counter.sent
            assert_equal(recover_submission(db, nodes, first, script), 'sent')
            assert_equal(counter.sent, [raw])
        self.sync_blocks(wait=.05)
        with closing(sqlite3.connect(path)) as db:
            assert_equal(recover_submission(db, nodes, first, script), 'sent')
            assert_equal(reconcile(db, verifier), [(1, subsidy, 'immature')])
        assert all(node.getblock(first, 0) == raw for node in self.nodes)
        self.log.info('PASS interrupted before submission, recovered saved bytes once after node restart')

        # The writer accepted the block, but the gateway never recorded the response.
        second = crash('after', 2)
        self.sync_blocks(wait=.05)
        assert_equal(verifier.getblockhash(2), second)
        with closing(sqlite3.connect(path)) as db:
            for _ in range(2):
                assert_equal(recover_submission(db, nodes, second, script), 'observed')
            assert_equal(reconcile(db, server)[-1], (2, subsidy, 'immature'))
        assert_equal(counter.sent, [raw])
        self.log.info('PASS interrupted after submission, both observers matched without resubmission')

        # Split the views, advance the other side, then reconnect at a competing block.
        third = crash('before', 3)
        disconnect_nodes(server, verifier)
        wait_until(lambda: server.getconnectioncount() == 0)
        winner, = owner.generatetoaddress(1, other)
        self.sync_blocks([verifier, owner], wait=.05)
        assert winner != third and server.getblockcount() == 2
        with closing(sqlite3.connect(path)) as db:
            held('different tips', recover_submission, db, nodes, third, script)
            assert_equal(reconcile(db, verifier)[-1], (3, subsidy, 'pending'))
        connect_nodes(server, verifier)
        self.sync_blocks(wait=.05)
        with closing(sqlite3.connect(path)) as db:
            for _ in range(2):
                assert_equal(recover_submission(db, nodes, third, script), 'superseded')
            assert_equal(reconcile(db, server)[-1], (3, subsidy, 'orphan'))
            assert_equal(db.execute('SELECT count(*),count(raw) FROM submissions').fetchone(), (3, 0))
        assert_equal(counter.sent, [raw])
        self.log.info('PASS different tips held, displaced candidate retired after reconnection')

        owner.generatetoaddress(99, other)
        self.sync_blocks(wait=.05)
        expected = [(1, subsidy, 'mature'), (2, subsidy, 'mature'), (3, subsidy, 'orphan')]
        with connection(server, script, path) as (client, _, db):
            assert_equal(reconcile(db, server), expected)
            assert_equal(reconcile(db, verifier), expected)
            assert_equal([recover_submission(db, nodes, item, script) for item in (first, second, third)],
                         ['sent', 'observed', 'superseded'])
            assert_equal(counter.sent, [raw])
            assert_equal(db.execute('SELECT count(*),sum(candidate) FROM shares').fetchone(), (3, 3))
            assert_equal(db.execute('SELECT count(*) FROM payments').fetchone(), (0,))
            assert_equal(db.execute('PRAGMA integrity_check').fetchone(), ('ok',))
            assert client.job(DIFFICULTIES[1])[8]
        owner.syncwithvalidationinterfacequeue()
        coins = owner.listunspent(101, 9999999, [dest])
        assert_equal(len(coins), 2)
        assert_equal(sum(units(x['amount']) for x in coins), 2*subsidy)
        assert_equal({x['txid'] for x in coins}, {server.getblock(b)['tx'][0] for b in (first, second)})
        assert all(node.getblockcount() == 102 and node.getblockhash(3) == winner for node in self.nodes)
        report = dict(mode='cli' if self.options.usecli else 'rpc', hardware=False, provider=False,
                      nodes=3, interrupted=3, recovered=len(counter.sent), observed=1, superseded=1,
                      credits=len(coins), credited=sum(units(x['amount']) for x in coins), payments=0,
                      first=first, second=second, retired=third, replacement=winner, height=102,
                      queues_empty=True, disagreement_held=True, restart=True)
        self.log.info('SUBMISSION %s', json.dumps(report, sort_keys=True))


if __name__ == '__main__':
    if sys.argv[1:2] == ['--worker']:
        interrupted_worker(*sys.argv[2:])
    else:
        SubmissionTest().main()
