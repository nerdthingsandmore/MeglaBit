#!/usr/bin/env python3
"""Exercise the development node's default fork choice, parking and finalization."""
from contextlib import closing
from decimal import Decimal
import json
import os
from pathlib import Path
import socket
import sys
import time

from test_framework.blocktools import create_block, create_coinbase
from test_framework.messages import CBlockHeader, ToHex
from test_framework.test_framework import BitcoinTestFramework, SkipTest
from test_framework.util import assert_equal, assert_raises_rpc_error

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'contrib/meglabit/staging'))
from history import History, Observation, read
from index import GENESIS
from regional.agreement import REGIONS, capture, compare


def inspect_chains(*nodes):
    # The three labels are sample slots only. Each participant is a local process.
    samples = {role: capture(lambda method, *args: getattr(node, method)(*args))
               for role, node in zip(REGIONS, nodes)}
    return compare(samples, int(time.time()))


def submit(source, node, digest):
    # Supply each mined block in a known order. An inactive fork can be
    # stored without a completed ConnectBlock result.
    result = node.submitblock(source.getblock(digest, 0))
    assert result in (None, 'inconclusive'), result
    assert_equal(node.getblockheader(digest)['hash'], digest)


def status(node, digest):
    found, = [tip for tip in node.getchaintips() if tip['hash'] == digest]
    return found['status']


def work(node, digest):
    return int(node.getblockheader(digest)['chainwork'], 16)


def observe(node):
    return Observation(GENESIS, node.getblockcount(), node.getbestblockhash(),
                       int(time.time()), frozenset(node.getrawmempool()))


class ForkChoice(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 4
        self.setup_clean_chain = True
        self.bind_to_localhost_only = False
        self.extra_args = [['-bind=127.0.0.1', '-rpcbind=127.0.0.1', '-rpcallowip=127.0.0.1',
                            '-connect=0'] for _ in range(4)]
        for i in (2, 3):
            self.extra_args[i].append('-disablewallet')

    def setup_network(self):
        self.setup_nodes()

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()
        if not __debug__ or os.geteuid() == 0 or socket.if_nameindex() != [(1, 'lo')]:
            raise SkipTest('Requires unprivileged isolated regtest on loopback only')

    def check_finalization(self, source, initial):
        node = self.nodes[3]
        # Advance only the observer clock. All actual blocks use the source clock.
        clock = int(time.time())+60
        node.setmocktime(clock)
        for digest in initial[:10]:
            submit(source, node, digest)
        assert_equal(node.getfinalizedblockhash(), '')
        node.setmocktime(clock+7199)
        submit(source, node, initial[10])
        early = node.getfinalizedblockhash()
        assert early in ('', GENESIS)
        node.setmocktime(clock+7200)
        submit(source, node, initial[11])
        assert_equal(node.getblockcount(), 12)
        assert_equal(node.getfinalizedblockhash(), initial[1])

        def alternate(height):
            candidate = create_block(int(initial[height-2], 16), create_coinbase(height), clock+1)
            candidate.nVersion = 4
            candidate.solve()
            return ToHex(CBlockHeader(candidate))

        assert_raises_rpc_error(-25, 'bad-header-finalization', node.submitheader, alternate(2))
        assert_equal(node.submitheader(alternate(3)), None)
        pinned = node.getbestblockhash()
        self.restart_node(3)
        assert_equal(node.getbestblockhash(), pinned)
        assert_equal(node.getfinalizedblockhash(), '')
        # Simulate normal uptime again with a fresh observation window.
        restart_time = int(time.time())
        node.setmocktime(restart_time+7201)
        submit(source, node, initial[12])
        assert_equal(node.getfinalizedblockhash(), initial[2])
        self.log.info('PASS default ten-block depth, simulated 7199/7200-second header ages, finalized header boundary and restart')

    def run_test(self):
        a, b, observer, _ = self.nodes
        for node in self.nodes:
            assert_equal(node.getblockhash(0), GENESIS)
            assert_equal(node.getconnectioncount(), 0)
        addr_a, addr_b = a.getnewaddress(), b.getnewaddress()
        initial = a.generatetoaddress(110, addr_a)
        self.check_finalization(a, initial)
        for digest in initial:
            submit(a, b, digest)
            submit(a, observer, digest)
        assert inspect_chains(a, b, observer)['agreed']
        db = Path(self.options.tmpdir)/'history.sqlite'
        store = History(db)
        cases = []
        with closing(store.db):
            for depth, switch in [(1, 2), (2, 3), (3, 5), (4, 9), (10, 21)]:
                common = a.getbestblockhash()
                assert_equal(b.getbestblockhash(), common)
                assert_equal(observer.getbestblockhash(), common)
                base = work(a, common)
                if depth == 4:
                    # Two valid alternatives spending the same disposable coin.
                    coin = a.listunspent(101)[0]
                    recipient = b.getnewaddress()
                    def payment(destination):
                        raw = a.createrawtransaction([dict(txid=coin['txid'], vout=coin['vout'])],
                                                     {destination: Decimal('24.99999000')})
                        signed = a.signrawtransactionwithwallet(raw)
                        assert signed['complete']
                        return signed['hex']

                    old, new = payment(recipient), payment(a.getnewaddress())
                    losing = a.sendrawtransaction(old)
                    winner = b.sendrawtransaction(new)
                first = a.generatetoaddress(depth, addr_a)
                if depth == 4:
                    lag = inspect_chains(a, b, observer)
                    assert_equal(lag['issues'], ['behind'])
                second = b.generatetoaddress(switch, addr_b)
                assert first[0] != second[0]
                # The observer receives B first, in contrast to A's own order.
                for digest in second[:depth]:
                    submit(b, observer, digest)
                for digest in first:
                    submit(a, observer, digest)
                for digest in second[:depth]:
                    submit(b, a, digest)
                assert_equal(work(a, first[-1]), work(a, second[depth-1]))
                assert_equal(a.getbestblockhash(), first[-1])
                assert_equal(observer.getbestblockhash(), second[depth-1])
                if depth == 4:
                    split = inspect_chains(a, b, observer)
                    assert 'equal-work-fork' in split['issues']
                    assert 'unequal-work-fork' in split['issues']
                    assert 'behind' in split['issues']
                    assert_equal(split['common_height'], a.getblockcount()-depth)
                    assert_equal(store.sync(a), first[-1])
                    route = '/v1/addresses/'+recipient
                    assert_equal(read(db, observe(a), route)[1]['balance_atomic'], '2499999000')
                    assert_equal(a.gettransaction(losing)['confirmations'], depth)
                for digest in second[depth:-1]:
                    submit(b, a, digest)
                    assert_equal(a.getbestblockhash(), first[-1])
                    assert_equal(status(a, digest), 'parked')
                if depth == 4:
                    self.restart_node(0)
                    assert_equal(a.getbestblockhash(), first[-1])
                    assert_equal(status(a, second[-2]), 'parked')
                    assert_equal(a.gettransaction(losing)['confirmations'], depth)
                    held = inspect_chains(a, b, observer)
                    assert 'parked-branch' in held['issues']
                    assert not held['agreed']
                for digest in second[depth:]:
                    submit(b, observer, digest)
                submit(b, a, second[-1])
                for node in (a, b, observer):
                    assert_equal(node.getbestblockhash(), second[-1])
                    assert_equal(status(node, second[-1]), 'active')
                    assert_equal(node.getfinalizedblockhash(), '')
                assert_equal(len({n.gettxoutsetinfo()['hash_serialized_3'] for n in (a, b, observer)}), 1)
                if depth == 4:
                    assert inspect_chains(a, b, observer)['agreed']
                    self.log.info('PASS lag, equal and unequal forks, parked branch and restored agreement distinguished')
                    assert_equal(read(db, observe(a), route)[0], 503)
                    assert_equal(store.sync(a), second[-1])
                    assert_equal(read(db, observe(a), route)[0], 404)
                    path = '/v1/transactions/'
                    assert_equal(read(db, observe(a), path+losing)[1]['status'], 'orphaned')
                    assert_equal(read(db, observe(a), path+winner)[1]['confirmations'], switch)
                    assert_equal(a.gettransaction(losing)['confirmations'], -switch)
                    assert_equal(a.gettransaction(winner)['confirmations'], switch)
                    self.log.info('PASS parked fork survived restart, replaced payment reconciled in wallet and history')
                step = work(a, first[0])-base
                assert_equal(work(a, first[-1])-base, step*depth)
                assert_equal(work(a, second[-1])-base, step*switch)
                cases.append(dict(depth=depth, switched_at=switch, work_unit=step,
                                  old_work=step*depth, new_work=step*switch))
                self.log.info('PASS first seen at equal work, local depth %d, active replacement length %d', depth, switch)
        assert inspect_chains(a, b, observer)['agreed']
        self.log.info('FORKCHOICE %s', json.dumps(dict(network='meglabitreg', cases=cases,
                      clock_simulated=True, finalization_depth=10, delay=7200, ledger_match=True,
                      nodes=4, height=a.getblockcount(), conflicting_payment=True)))


if __name__ == '__main__':
    ForkChoice().main()
