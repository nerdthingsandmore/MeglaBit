#!/usr/bin/env python3
"""Five disposable nodes, a private DNS answer and a hub outage. Use check_continuity.sh."""
from decimal import Decimal
import json
import os
from pathlib import Path
import socket
import socketserver
import struct
from threading import Thread
import time

from test_framework.test_framework import BitcoinTestFramework, SkipTest
from test_framework.util import assert_equal, connect_nodes, wait_until


class Seed(socketserver.BaseRequestHandler):
    """Answer only the two fixture names. Never forward a query."""
    def handle(self):
        packet, channel = self.request
        if len(packet) < 17 or packet[4:6] != b'\x00\x01':
            return
        end = packet.find(b'\0', 12)
        if end < 0 or end + 5 > len(packet):
            return
        question = packet[12:end+5]
        valid = packet[12:end] == b'\x04seed\x08meglabit\x04test'
        if not valid and packet[12:end] != b'\x07missing\x08meglabit\x04test':
            return
        answer = b''
        if valid and question[-4:] == b'\x00\x01\x00\x01':
            self.server.hits += 1
            answer = struct.pack('!HHHIH4s', 0xc00c, 1, 1, 0, 4, socket.inet_aton('127.0.0.1'))
        if not valid:
            self.server.misses += 1
        header = packet[:2] + struct.pack('!HHHHH', 0x8580 if valid else 0x8583, 1, int(bool(answer)), 0, 0)
        channel.sendto(header + question + answer, self.client_address)


class Continuity(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 5
        self.setup_clean_chain = True
        self.bind_to_localhost_only = False
        self.extra_args = [['-bind=127.0.0.1', '-rpcbind=127.0.0.1', '-rpcallowip=127.0.0.1',
                            '-connect=0', '-dns=1', '-onlynet=ipv4'] for _ in range(self.num_nodes)]
        for i in (0, 3, 4):
            self.extra_args[i].append('-disablewallet')

    def add_options(self, parser):
        parser.add_argument('--samples', type=int, default=4)
        parser.add_argument('--interval', type=int, default=1)

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()
        if (not __debug__ or os.geteuid() == 0 or socket.if_nameindex() != [(1, 'lo')] or
                Path('/etc/resolv.conf').read_text() != 'nameserver 127.0.0.1\noptions attempts:1 timeout:1\n'):
            raise SkipTest('requires check_continuity.sh and the isolated resolver')
        assert 2 <= self.options.samples <= 100 and 0 <= self.options.interval <= 10
        assert self.options.interval * self.options.samples <= 500

    def setup_network(self):
        self.setup_nodes()

    def check_set(self, participants):
        hashes = {n.gettxoutsetinfo()['hash_serialized_3'] for n in participants}
        assert_equal(len(hashes), 1)
        assert len(hashes.pop()) == 64

    def run_test(self):
        hub, left, right, fresh, manual = self.nodes
        for node in self.nodes:
            assert_equal(node.getblockchaininfo()['chain'], 'regtest')
            assert_equal(node.getblockcount(), 0)
            assert_equal(node.getconnectioncount(), 0)
        connect_nodes(left, hub)
        connect_nodes(right, hub)
        wait_until(lambda: hub.getconnectioncount() == 2)
        source = left.getnewaddress()
        destination = right.getnewaddress()
        first = left.generatetoaddress(101, source)[-1]
        self.sync_blocks(self.nodes[:3], wait=0.05)
        self.stop_node(0)
        wait_until(lambda: not left.getconnectioncount() and not right.getconnectioncount())
        left.generatetoaddress(1, source)
        time.sleep(1)
        assert_equal(right.getbestblockhash(), first)
        assert_equal(left.getblockcount(), 102)
        self.log.info('Disconnected control retained the old tip as expected')
        start = time.monotonic()
        connect_nodes(right, left)
        self.sync_blocks([left, right], wait=0.05)
        recovered = time.monotonic() - start
        assert_equal(right.getblockcount(), 102)
        with socketserver.UDPServer(('127.0.0.1', 53), Seed) as dns:
            dns.hits = dns.misses = 0
            thread = Thread(target=dns.serve_forever, daemon=True)
            thread.start()
            try:
                fresh.addnode('missing.meglabit.test:'+str(left.p2p_port), 'onetry')
                wait_until(lambda: dns.misses > 0, timeout=6)
                assert_equal(fresh.getconnectioncount(), 0)
                assert_equal(fresh.getblockcount(), 0)
                fresh.addnode('seed.meglabit.test:'+str(left.p2p_port), 'onetry')
                wait_until(lambda: dns.hits > 0 and fresh.getconnectioncount() == 1, timeout=6)
                connect_nodes(manual, right)
                wait_until(lambda: manual.getconnectioncount() == 1)
                self.sync_blocks(self.nodes[1:], wait=0.05)
                self.check_set(self.nodes[1:])
            finally:
                dns.shutdown()
                thread.join(timeout=3)
        assert all(n.getblockcount() == 102 for n in self.nodes[1:])
        self.log.info('Fresh DNS and manual peers agreed on the tip and unspent outputs with the hub offline')
        txid = left.sendtoaddress(destination, Decimal('1.00000001'))
        wait_until(lambda: all(txid in n.getrawmempool() for n in self.nodes[1:]), timeout=45)
        right.generatetoaddress(1, destination)
        self.sync_blocks(self.nodes[1:], wait=0.05)
        assert_equal(right.gettransaction(txid)['amount'], Decimal('1.00000001'))
        assert_equal(right.gettransaction(txid)['confirmations'], 1)
        self.start_node(0)
        assert_equal(hub.getblockcount(), 101)
        connect_nodes(hub, left)
        wait_until(lambda: hub.getconnectioncount() == 1)
        self.sync_blocks(wait=0.05)
        self.check_set(self.nodes)
        latencies = []
        started = time.monotonic()
        for i in range(self.options.samples):
            if i == self.options.samples // 2:
                self.stop_node(4)
                wait_until(lambda: right.getconnectioncount() == 1)
                left.generatetoaddress(1, source)
                self.sync_blocks(self.nodes[:4], wait=0.05)
                self.start_node(4)
                assert_equal(manual.getblockcount()+1, left.getblockcount())
                connect_nodes(manual, right)
                wait_until(lambda: manual.getconnectioncount() == 1)
                self.sync_blocks(wait=0.05)
                self.check_set(self.nodes)
                self.log.info('Restarted peer recovered a missed block')
            miner = (left, right)[i % 2]
            address = (source, destination)[i % 2]
            before = time.monotonic()
            tip = miner.generatetoaddress(1, address)[0]
            self.sync_blocks(wait=0.025)
            assert all(n.getbestblockhash() == tip for n in self.nodes)
            latencies.append(round(time.monotonic()-before, 4))
            if i+1 < self.options.samples:
                time.sleep(self.options.interval)
        self.check_set(self.nodes)
        assert_equal(left.getblockcount(), 104+self.options.samples)
        assert_equal(right.gettransaction(txid)['confirmations'], 2+self.options.samples)
        self.log.info('CONTINUITY %s', json.dumps(dict(simulated=True, nodes=5, height=left.getblockcount(),
                      samples=len(latencies), seconds=round(time.monotonic()-started, 3),
                      maximum_seconds=max(latencies), recovery_seconds=round(recovered, 3),
                      dns=True, manual=True, restart=True, payment=True, utxo_match=True)))


if __name__ == '__main__':
    Continuity().main()
