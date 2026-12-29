#!/usr/bin/env python3
"""Verify both wallets, relay, fees and supply on each successive private block."""
from decimal import Decimal
import json
import os
from pathlib import Path
import socket
import sys
import time

from test_framework.messages import COIN
from test_framework.test_framework import BitcoinTestFramework, SkipTest
from test_framework.util import assert_equal, connect_nodes, wait_until

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'contrib/meglabit/staging'))
from index import GENESIS, atomic

REWARD = 25 * COIN


class Sustained(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 3
        self.setup_clean_chain = True
        self.supports_cli = True
        self.bind_to_localhost_only = False
        self.extra_args = [['-bind=127.0.0.1', '-rpcbind=127.0.0.1', '-rpcallowip=127.0.0.1',
                            '-connect=0', '-discover=0', '-dnsseed=0', '-txbroadcastinterval=100']
                           for _ in range(self.num_nodes)]
        self.extra_args[2].append('-disablewallet')

    def add_options(self, parser):
        parser.add_argument('--rounds', type=int, default=8)
        parser.add_argument('--period', type=float, default=0)
        parser.add_argument('--relay-binary', type=Path,
                            help='use a separate wallet-free daemon for the relay')
        parser.add_argument('--relay-restart-every', type=int, default=0,
                            help='restart the relay with a pending payment at this interval')

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()
        if not __debug__ or os.geteuid() == 0 or socket.if_nameindex() != [(1, 'lo')]:
            raise SkipTest('Requires unprivileged nodes in an isolated loopback network')
        assert 2 <= self.options.rounds <= 500 and 0 <= self.options.period <= 10
        assert 0 <= self.options.relay_restart_every < self.options.rounds

    def setup_network(self):
        if self.options.relay_binary is not None:
            self.add_nodes(self.num_nodes, self.extra_args, binary=[
                self.options.bitcoind, self.options.bitcoind,
                str(self.options.relay_binary.resolve(strict=True))])
            self.start_nodes()
        else:
            self.setup_nodes()
        self.join()

    def join(self):
        for wallet in self.nodes[:2]:
            connect_nodes(wallet, self.nodes[2])
        self.sync_blocks(wait=.05)

    def check_wallets(self, funds):
        for wallet, expected in zip(self.nodes, funds):
            wallet.syncwithvalidationinterfacequeue()
            info = wallet.getwalletinfo()
            assert_equal(atomic(info['unconfirmed_balance']), 0)
            assert_equal(atomic(info['balance'])+atomic(info['immature_balance']), expected)

    def agree(self, tip, height):
        views = [node.gettxoutsetinfo() for node in self.nodes]
        assert_equal(len({v['hash_serialized_3'] for v in views}), 1)
        for view in views:
            assert_equal((view['bestblock'], view['height']), (tip, height))
            assert_equal(atomic(view['total_amount']), height*REWARD)
        return views[0]['hash_serialized_3']

    def run_test(self):
        a, b, relay = self.nodes
        wallets = (a, b)
        for node in self.nodes:
            assert_equal(node.getblockhash(0), GENESIS)
            job = node.getblocktemplate()
            assert_equal((job['height'], job['previousblockhash'], job['coinbasevalue'], job['bits']),
                         (1, GENESIS, REWARD, '207fffff'))
        addresses = [wallet.getnewaddress() for wallet in wallets]
        for address in addresses:
            tip = a.generatetoaddress(101, address)[-1]
            self.sync_blocks(wait=.05)
        height = 202
        funds = [101*REWARD]*2
        self.check_wallets(funds)
        self.agree(tip, height)
        first = time.monotonic()
        previous = first
        sends, ids, fees, gaps = [], set(), 0, []
        relay_restarts = 0
        for n in range(self.options.rounds):
            # Keep each payment in its own block, alternating the direction.
            time.sleep(max(0, first+n*self.options.period-time.monotonic()))
            started = time.monotonic()
            sender, receiver = n % 2, 1 - n % 2
            pay, receive = wallets[sender], wallets[receiver]
            units = 1000000 + n + 1
            txid = pay.sendtoaddress(addresses[receiver], Decimal(units)/COIN)
            assert txid not in ids
            ids.add(txid)
            self.sync_mempools(wait=.05, timeout=20)
            for node in self.nodes:
                assert_equal(node.getrawmempool(), [txid])
            interval = self.options.relay_restart_every
            if interval and (n+1) % interval == 0 and n+1 < self.options.rounds:
                self.restart_node(2)
                wait_until(lambda: relay.getmempoolinfo()['loaded'])
                assert_equal(relay.getrawmempool(), [txid])
                self.join()
                self.sync_mempools(wait=.05, timeout=20)
                relay_restarts += 1
                self.log.info('PASS relay restart retained the pending payment at round %d', n+1)
            fee = atomic(-pay.gettransaction(txid)['fee'])
            assert 0 < fee < units
            fees += fee
            old = tip
            tip, = receive.generatetoaddress(1, addresses[receiver])
            height += 1
            self.sync_blocks(wait=.05, timeout=20)
            for node in self.nodes:
                block = node.getblock(tip)
                assert_equal((block['height'], block['previousblockhash']), (height, old))
                assert_equal(block['tx'][1:], [txid])
                assert_equal(node.getrawmempool(), [])
                assert_equal(atomic(node.getblockstats(tip, ['totalfee'])['totalfee']), fee)
            funds[sender] -= units + fee
            funds[receiver] += units + fee + REWARD
            self.check_wallets(funds)
            credit = receive.gettransaction(txid)
            assert_equal((atomic(credit['amount']), credit['confirmations']), (units, 1))
            utxo = self.agree(tip, height)
            now = time.monotonic()
            sends.append(now-started)
            gaps.append(now-previous)
            previous = now
            self.log.info('SAMPLE %d %s %s %s %d %d %.4f', height, tip, txid, utxo, units, fee, sends[-1])
            if (n+1) % 30 == 0:
                self.log.info('PASS %d payments through height %d', n+1, height)
        elapsed = time.monotonic()-first
        assert elapsed >= (self.options.rounds-1)*self.options.period
        for i in range(3):
            self.stop_node(i)
        for i in range(3):
            self.start_node(i)
        self.join()
        self.check_wallets(funds)
        assert_equal(self.agree(tip, height), utxo)
        for node in self.nodes:
            assert node.verifychain(4, 0)
        for wallet in wallets:
            for txid in ids:
                assert wallet.gettransaction(txid)['confirmations'] > 0
        summary = dict(height=height, tip=tip, utxo=utxo, nodes=3, payments=len(ids), fees=fees,
                       funds=funds, restart=True, relay=True, relay_restarts=relay_restarts,
                       elapsed=round(elapsed, 3),
                       period=self.options.period, max_gap=round(max(gaps), 3),
                       longest_payment=round(max(sends), 3), total_atomic=height*REWARD)
        self.log.info('PASS sustained %s', json.dumps(summary, sort_keys=True))


if __name__ == '__main__':
    Sustained().main()
