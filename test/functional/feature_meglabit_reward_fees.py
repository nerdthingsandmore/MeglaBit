#!/usr/bin/env python3
"""Regtest reward accounting and concurrent explorer reads across a one-block fork."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from decimal import Decimal
import json
import os
from pathlib import Path
import socket
import sys
from threading import Barrier, Thread
import time
from urllib.parse import quote

from test_framework.blocktools import create_block, create_coinbase
from test_framework.messages import COIN, CTransaction, CTxOut, FromHex, ToHex
from test_framework.script import CScript
from test_framework.test_framework import BitcoinTestFramework, SkipTest
from test_framework.util import (assert_equal, assert_raises_rpc_error, connect_nodes,
                                 disconnect_nodes, wait_until)

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'contrib/meglabit/staging'))
from check_portal_load import request
from history import GENESIS, History, Observation, script_for, verify_history
from index import atomic
from portal import Portal


SUBSIDY = 25 * COIN
FEES = (2101, 3503)
MAXIMUM = SUBSIDY + sum(FEES)
SPEND_FEE = 1200


def candidate(job, destinations, difference):
    # The shared BCH fixture applies a 150-block halving. Set both outputs
    # explicitly so our oracle is independent of that schedule and of the GBT.
    assert_equal(job['height'], 150)
    reward = create_coinbase(150, nValue=0)
    reward.vin[0].scriptSig = CScript([150, b'MeglaBit fee boundary'])
    reward.vout = [CTxOut(SUBSIDY, destinations[0]), CTxOut(sum(FEES)+difference, destinations[1])]
    reward.rehash()
    transactions = []
    for entry in job['transactions']:
        tx = FromHex(CTransaction(), entry['data'])
        tx.rehash()
        assert_equal(tx.hash, entry['txid'])
        transactions.append(tx)
    block = create_block(job['previousblockhash'], reward, job['curtime'], txns=transactions)
    block.nVersion = job['version']
    block.nBits = int(job['bits'], 16)
    block.solve()
    return block


def observe(node):
    info = node.getblockchaininfo()
    assert_equal(info['chain'], 'regtest')
    return Observation(GENESIS, info['blocks'], info['bestblockhash'],
                       int(time.time()), frozenset(node.getrawmempool()))


class CheckedHistory(History):
    during_update = None

    def add_transaction(self, db, height, position, tx):
        super().add_transaction(db, height, position, tx)
        if height == 150 and position == 0 and self.during_update:
            assert db.in_transaction
            hook, self.during_update = self.during_update, None
            hook()


@contextmanager
def readers(path, state):
    with Portal(path, lambda: state[0]) as server, ThreadPoolExecutor(max_workers=4) as pool:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            def group(routes, status=200):
                gate = Barrier(4, timeout=6)

                def fetch(route):
                    gate.wait()
                    return request(server.server_port, route, status)

                assert_equal(len(routes), 4)
                return list(pool.map(fetch, routes))
            yield group
        finally:
            server.shutdown()
            thread.join(5)
            assert not thread.is_alive()


class RewardFees(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 3
        self.setup_clean_chain = True
        self.supports_cli = True
        self.bind_to_localhost_only = False
        self.extra_args = [['-bind=127.0.0.1', '-rpcbind=127.0.0.1', '-rpcallowip=127.0.0.1',
                            '-connect=0', '-discover=0', '-dnsseed=0'] for _ in range(self.num_nodes)]
        self.extra_args[2].append('-disablewallet')

    def setup_network(self):
        self.setup_nodes()
        connect_nodes(self.nodes[0], self.nodes[1])
        connect_nodes(self.nodes[1], self.nodes[2])
        self.sync_all()

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()
        if not __debug__ or os.geteuid() == 0 or socket.if_nameindex() != [(1, 'lo')]:
            raise SkipTest('Requires disposable unprivileged nodes in a loopback-only network')

    def check_block(self, node, block, delta):
        assert_equal(node.getbestblockhash(), block.hash)
        stats = node.getblockstats(block.hash, ['subsidy', 'totalfee'])
        assert_equal(atomic(stats['subsidy']), SUBSIDY)
        assert_equal(atomic(stats['totalfee']), sum(FEES))
        reward = node.getblock(block.hash, 2)['tx'][0]
        assert_equal([atomic(o['value']) for o in reward['vout']], [SUBSIDY, sum(FEES)+delta])
        # Fees transfer existing coins. A short claim reduces actual issuance.
        assert_equal(atomic(node.gettxoutsetinfo()['total_amount']), 150*SUBSIDY+delta)
        assert_equal(node.getrawmempool(), [])

    def run_test(self):
        payer, recipient, observer = self.nodes
        for node in self.nodes:
            assert_equal(node.getblockhash(0), GENESIS)
        mining = payer.getnewaddress()
        payee, base, extras = [recipient.getnewaddress() for _ in range(3)]
        scripts = [CScript(bytes.fromhex(script_for(addr))) for addr in (base, extras)]
        rewards = payer.generatetoaddress(149, mining)
        self.sync_blocks()
        for node in self.nodes:
            job = node.getblocktemplate()
            assert_equal((job['height'], job['transactions'], job['coinbasevalue']), (150, [], SUBSIDY))
            assert_equal(atomic(node.gettxoutsetinfo()['total_amount']), 149*SUBSIDY)
        fees = {}
        for source, fee in zip(rewards, FEES):
            reward = payer.getblock(source, 2)['tx'][0]
            n, = [o['n'] for o in reward['vout'] if atomic(o['value']) == SUBSIDY]
            raw = payer.createrawtransaction([dict(txid=reward['txid'], vout=n)],
                                             {payee: format(Decimal(SUBSIDY-fee)/COIN, ".8f")})
            signed = payer.signrawtransactionwithwallet(raw)
            assert signed['complete']
            txid = payer.sendrawtransaction(signed['hex'])
            assert_equal(atomic(-payer.gettransaction(txid)['fee']), fee)
            fees[txid] = fee
        self.sync_all()
        for node in self.nodes:
            wait_until(lambda: len(node.getblocktemplate()['transactions']) == 2, timeout=30)
            job = node.getblocktemplate()
            assert_equal({tx['txid']: tx['fee'] for tx in job['transactions']}, fees)
            assert_equal(job['coinbasevalue'], MAXIMUM)
            assert_equal(job['previousblockhash'], rewards[-1])
        low, exact, high = [candidate(job, scripts, change) for change in (-1, 0, 1)]
        # A compact block can reach the next peer before our second RPC.
        # Isolate all three so each checks the first submission independently.
        disconnect_nodes(payer, recipient)
        disconnect_nodes(recipient, observer)
        wait_until(lambda: all(n.getconnectioncount() == 0 for n in self.nodes))
        success = '' if self.options.usecli else None
        for node in self.nodes:
            for block, expected in ((low, success), (exact, success), (high, 'bad-cb-amount')):
                assert_equal(node.getblocktemplate({'mode': 'proposal', 'data': ToHex(block)}), expected)
            assert_equal(node.submitblock(ToHex(high)), 'bad-cb-amount')
            assert_equal(node.submitblock(ToHex(high)), 'duplicate-invalid')
            assert_equal(node.getbestblockhash(), rewards[-1])
            assert_equal(set(node.getrawmempool()), set(fees))
        self.log.info('PASS three empty and fee templates, split reward proposals and excess rejected')
        connect_nodes(payer, recipient)
        assert_equal(observer.submitblock(ToHex(low)), success)
        assert_equal(payer.submitblock(ToHex(exact)), success)
        self.sync_blocks(nodes=[payer, recipient])
        self.check_block(observer, low, -1)
        self.check_block(payer, exact, 0)
        self.check_block(recipient, exact, 0)
        self.log.info('PASS both valid branches, one-unit issuance difference and unchanged subsidy')
        self.check_history(payer, recipient, observer, mining, fees, payee, extras, low, exact)

    def check_history(self, payer, recipient, observer, mining, fees, payee, extras, low, exact):
        path = Path(self.options.tmpdir)/'history.sqlite'
        index = CheckedHistory(path)
        state = [observe(observer)]
        payment = next(iter(fees))
        tx_path = '/v1/transactions/'
        address_path = '/v1/addresses/'
        routes = ['/v1/blocks/150', tx_path + payment, address_path + quote(extras, safe=''),
                  address_path + quote(payee, safe='')]
        received = 2*SUBSIDY - sum(FEES)

        def check(results, block, delta, confirmations, spent=False):
            record, tx, fee_address, recipient_address = results
            assert_equal(record['hash'], block.hash)
            assert_equal(record['confirmations'], confirmations)
            assert_equal(tx['block'], block.hash)
            assert_equal(tx['fee_atomic'], str(fees[payment]))
            assert_equal(fee_address['balance_atomic'], '0' if spent else str(sum(FEES)+delta))
            assert_equal(len(fee_address['items']), 2 if spent else 1)
            assert_equal(recipient_address['balance_atomic'], str(received))
            assert_equal(len(recipient_address['items']), 2)

        with closing(index.db), readers(path, state) as read:
            assert_equal(index.sync(observer), low.hash)
            check(read(routes), low, -1, 1)
            tip, = payer.generatetoaddress(1, mining)
            connect_nodes(recipient, observer)
            self.sync_blocks()
            assert_equal(observer.getbestblockhash(), tip)
            current = observe(observer)
            assert_equal(current.height, 151)
            assert_equal(observer.getblockhash(150), exact.hash)

            def during_replacement():
                # Four readers use the last complete observation while the writer
                # has replaced the coinbase but has not inserted the payments.
                check(read(routes), low, -1, 1)
                state[0] = current
                # With the new observation, the uncommitted index must fail closed.
                for response in read(routes, 503):
                    assert_equal(response, {'error': 'index unavailable'})

            index.during_update = during_replacement
            assert_equal(index.sync(observer), tip)
            assert index.during_update is None
            check(read(routes), exact, 0, 2)
            for response in read([p+'?tip='+low.hash for p in routes], 409):
                assert_equal(response, {'error': 'chain changed'})
            orphan, winner, a, b = read([tx_path+low.vtx[0].hash, tx_path+exact.vtx[0].hash,
                                         *[tx_path+txid for txid in fees]])
            assert_equal((orphan['status'], orphan['confirmations']), ('orphaned', 0))
            assert_equal((winner['status'], winner['total_atomic']), ('confirmed', str(MAXIMUM)))
            for tx in (a, b):
                assert_equal((tx['block'], tx['confirmations']), (exact.hash, 2))
            assert_equal(atomic(recipient.getbalance()), received)
            assert_equal(atomic(recipient.getwalletinfo()['immature_balance']), MAXIMUM)
            assert_equal(index.db.execute('PRAGMA integrity_check').fetchone(), ('ok',))
            self.log.info('PASS four concurrent clients, stale data withheld and replaced reward removed')
        self.restart_node(2)
        connect_nodes(recipient, observer)
        self.sync_blocks()
        views = [node.gettxoutsetinfo() for node in self.nodes]
        assert_equal(len({v['hash_serialized_3'] for v in views}), 1)
        for node, view in zip(self.nodes, views):
            assert_equal(atomic(view['total_amount']), 151*SUBSIDY)
            assert_equal(view['bestblock'], tip)
            assert node.verifychain(4, 0)
        state[0] = observe(observer)
        output = sum(FEES) - SPEND_FEE
        raw = recipient.createrawtransaction([dict(txid=exact.vtx[0].hash, vout=1)],
                                             {payer.getnewaddress(): format(Decimal(output)/COIN, '.8f')})
        signed = recipient.signrawtransactionwithwallet(raw)
        assert signed['complete']
        signed_id = recipient.decoderawtransaction(signed['hex'])['txid']
        spend = None
        live = ['/v1/tip', tx_path+exact.vtx[0].hash, routes[2], tx_path+low.vtx[0].hash]
        index = History(path)
        with closing(index.db), readers(path, state) as read:
            for height in range(152, 252):
                start = time.monotonic()
                if height == 249:
                    assert_raises_rpc_error(-26, 'bad-txns-premature-spend-of-coinbase',
                                            recipient.sendrawtransaction, signed['hex'])
                    assert_equal(recipient.getrawmempool(), [])
                if height == 251:
                    assert_equal(atomic(recipient.getbalance()), received+MAXIMUM)
                    spend = recipient.sendrawtransaction(signed['hex'])
                    self.sync_mempools(wait=0.05)
                tip, = payer.generatetoaddress(1, mining)
                self.sync_blocks(wait=0.05)
                state[0] = observe(observer)
                assert_equal(state[0].height, height)
                assert_equal(index.sync(observer), tip)
                info, winner, address, orphan = read(live)
                assert_equal((info['ready'], info['hash'], info['indexed_hash']), (True, tip, tip))
                assert_equal(winner['confirmations'], height-149)
                assert_equal(winner['outputs']['items'][1]['spent_by'], spend)
                assert_equal(address['balance_atomic'], '0' if spend else str(sum(FEES)))
                assert_equal((orphan['status'], orphan['confirmations']), ('orphaned', 0))
                if height in (248, 249):
                    assert_equal(atomic(recipient.getwalletinfo()['immature_balance']), MAXIMUM)
                    # The mempool evaluates the next block. The wallet separately
                    # waits for the chain to reach the maturity height.
                    for node in self.nodes:
                        result, = node.testmempoolaccept([signed['hex']])
                        assert_equal(result['txid'], signed_id)
                        assert_equal(result['allowed'], height == 249)
                        assert_equal(node.getrawmempool(), [])
                if height % 25 == 1:
                    self.log.info('PASS four explorer reads per block through height %d', height)
                # Stay within the existing portal request budget.
                time.sleep(max(0, start+0.4-time.monotonic()))
        assert_equal(spend, signed_id)
        assert_equal(atomic(recipient.getbalance()), received+SUBSIDY)
        assert_equal(atomic(recipient.getwalletinfo()['immature_balance']), 0)
        assert_equal(atomic(payer.gettransaction(spend)['amount']), output)
        views = [node.gettxoutsetinfo() for node in self.nodes]
        assert_equal(len({v['hash_serialized_3'] for v in views}), 1)
        for node, view in zip(self.nodes, views):
            assert_equal(view['bestblock'], tip)
            assert_equal(atomic(view['total_amount']), 251*SUBSIDY)
            assert_equal(atomic(node.getblockstats(tip, ['totalfee'])['totalfee']), SPEND_FEE)
            assert_equal(node.gettxout(exact.vtx[0].hash, 1), '' if self.options.usecli else None)
            assert node.verifychain(4, 0)
        for db in (path, path.with_name('rebuild.sqlite')):
            history = History(db)
            with closing(history.db), readers(db, state) as read:
                assert_equal(history.sync(observer), tip)
                check(read(routes), exact, 0, 102, spent=True)
                history.db.execute('BEGIN')
                counts = verify_history(history.db, observer)
                history.db.rollback()
                assert_equal((counts['blocks'], counts['txs'], counts['spends']), (252, 255, 3))
        result = dict(tip=tip, lower=low.hash, winner=exact.hash, height=251, fee_atomic=sum(FEES),
                      limit_atomic=MAXIMUM, lower_claim_atomic=MAXIMUM-1, receiver_atomic=received,
                      total_atomic=251*SUBSIDY, utxo=views[0]['hash_serialized_3'], counts=counts,
                      observed_blocks=100, reads=400, spend=spend, spend_fee_atomic=SPEND_FEE,
                      premature_rejected=True, first_allowed_height=250, spent_output_atomic=output,
                      readers=4, unavailable=4, stale_page=4, rejected=3, restart=True, rebuilt=True)
        self.log.info('PASS reward and explorer result %s', json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    RewardFees().main()
