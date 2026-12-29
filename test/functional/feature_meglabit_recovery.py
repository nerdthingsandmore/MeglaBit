#!/usr/bin/env python3
"""Disposable loopback triangle, wallet restoration, loss and reorg drill."""
import json
import shutil
import time
import sys
from decimal import Decimal
from pathlib import Path

from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal, connect_nodes_bi, disconnect_nodes


sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from contrib.meglabit.staging.index import Index


class Recovery(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 3
        self.setup_clean_chain = True
        self.bind_to_localhost_only = False
        self.extra_args = [["-bind=127.0.0.1", "-rpcbind=127.0.0.1",
                            "-rpcallowip=127.0.0.1", "-connect=0", "-txindex=1"]
                           for _ in range(3)]

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()

    def run_test(self):
        a, b, c = self.nodes
        connect_nodes_bi(a, c)
        sink = c.getnewaddress()
        addr = a.getnewaddress()
        wallet = Path(b.datadir, 'regtest/wallets/wallet.dat')
        backup = Path(b.datadir, 'wallet.bak')
        target = b.getnewaddress()
        b.backupwallet(str(backup))
        a.generatetoaddress(101, addr)
        self.sync_blocks()
        payment = a.sendtoaddress(target, Decimal('2.00000001'))
        self.sync_mempools()
        a.generatetoaddress(1, addr)
        self.sync_blocks()
        assert_equal(b.getbalance(), Decimal('2.00000001'))
        self.stop_node(1)
        wallet.rename(wallet.with_suffix('.original'))
        shutil.copy2(backup, wallet)
        a.generatetoaddress(2, addr)
        self.sync_blocks([a, c])
        start = time.monotonic()
        self.start_node(1)
        connect_nodes_bi(b, a)
        connect_nodes_bi(b, c)
        self.sync_blocks()
        recovery = time.monotonic() - start
        assert_equal(b.gettransaction(payment)['confirmations'], 3)
        assert_equal(b.getbalance(), Decimal('2.00000001'))
        spend = b.sendtoaddress(sink, Decimal('1.00000001'))
        self.sync_mempools()
        a.generatetoaddress(1, addr)
        self.sync_blocks()
        assert_equal(c.getreceivedbyaddress(sink), Decimal('1.00000001'))
        disconnect_nodes(c, a)
        disconnect_nodes(c, b)
        assert_equal(c.getconnectioncount(), 0)
        stale = c.generatetoaddress(1, sink)[0]
        index = Index(Path(self.options.tmpdir, 'explorer.sqlite'))
        assert_equal(index.sync(c), stale)
        stale_tx = c.getblock(stale)['tx'][0]
        assert_equal(index.confirmations(stale_tx), 1)
        winner = a.generatetoaddress(2, addr)[-1]
        self.sync_blocks([a, b])
        assert stale != winner
        connect_nodes_bi(c, a)
        connect_nodes_bi(c, b)
        self.sync_blocks(timeout=30)
        for node in self.nodes:
            assert_equal(node.getbestblockhash(), winner)
            assert_equal(node.getrawtransaction(spend, True)['confirmations'], 3)
        assert_equal(c.getblock(stale)['confirmations'], -1)
        assert_equal(index.sync(c), winner)
        assert_equal(index.confirmations(stale_tx), 0)
        assert_equal(index.confirmations(spend), 3)
        index.db.close()
        self.restart_node(2, extra_args=self.extra_args[2]+['-reindex'])
        connect_nodes_bi(c, a)
        connect_nodes_bi(c, b)
        self.sync_blocks()
        assert_equal(c.getbestblockhash(), winner)
        assert_equal(c.getrawtransaction(spend, True)['confirmations'], 3)
        rebuilt = Index(':memory:')
        assert_equal(rebuilt.sync(c), winner)
        assert_equal(rebuilt.confirmations(spend), 3)
        rebuilt.db.close()
        self.log.info('RECOVERY %s', json.dumps(dict(height=c.getblockcount(),
                      tip=winner, stale=stale, backup_payment=payment, restored_spend=spend,
                      restart_catchup_seconds=round(recovery, 3), reindex=True)))


if __name__ == '__main__':
    Recovery().main()
