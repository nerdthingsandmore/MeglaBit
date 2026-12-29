#!/usr/bin/env python3
"""Check the recovery boundary for imports and seed changes on disposable nodes."""
from decimal import Decimal
from hashlib import sha256
import os
from pathlib import Path
from shutil import copyfile
import socket

from test_framework.address import base58_to_byte, byte_to_base58
from test_framework.test_framework import BitcoinTestFramework, SkipTest
from test_framework.util import assert_equal, assert_raises_rpc_error, connect_nodes_bi


class WalletHistory(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 3
        self.setup_clean_chain = True
        self.bind_to_localhost_only = False
        self.extra_args = [['-bind=127.0.0.1', '-rpcbind=127.0.0.1', '-rpcallowip=127.0.0.1',
                            '-connect=0', '-keypool=8', '-debugexclude=rpc'] for _ in range(3)]

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()
        if (not __debug__ or os.geteuid() == 0 or socket.if_nameindex() != [(1, 'lo')]
                or self.options.trace_rpc or self.options.nocleanup or self.options.noshutdown):
            raise SkipTest('Requires isolated loopback, unprivileged account, cleanup and no RPC tracing')

    def run_test(self):
        payer, owner, restore = self.nodes
        assert_equal(owner.getblockhash(0), '7a6e4d7e0a7c97071c2ca945dc5a9be1e8f476171eabdd819b2af84ba1636c39')
        backup_dir = Path(restore.datadir, 'regtest', 'wallets')
        miner = payer.getnewaddress()
        payer.generatetoaddress(110, miner)
        self.sync_blocks(wait=0.05)

        # Copy a key between disposable test wallets via RPC only. Never put it
        # in process arguments, test output, fixtures or an exported wallet dump.
        payer.createwallet('donor')
        donor = payer.get_wallet_rpc('donor')
        imported = donor.getnewaddress()
        local_key = donor.dumpprivkey(imported)
        payer.unloadwallet('donor')
        material, version = base58_to_byte(local_key)
        assert version == 193 and len(material) == 33 and material[-1] == 1
        before = owner.getwalletinfo()['hdseedid']
        invalid = [byte_to_base58(material, b) for b in (128, 239)]
        invalid.append(local_key[:-1] + ('2' if local_key[-1] == '1' else '1'))
        for wrong in invalid:
            assert_raises_rpc_error(-5, 'Invalid private key encoding', owner.importprivkey, wrong, '', False)
            assert_raises_rpc_error(-5, 'Invalid private key', owner.sethdseed, True, wrong)
            assert owner.getwalletinfo()['hdseedid'] == before
            assert not owner.getaddressinfo(imported)['ismine']
        restore.createwallet('view', True)
        view = restore.get_wallet_rpc('view')
        assert_raises_rpc_error(-4, 'private keys disabled', view.importprivkey, local_key, '', False)
        assert_raises_rpc_error(-4, 'private keys disabled', view.sethdseed, True, local_key)
        self.log.info('PASS foreign versions and checksum rejected on import and seed change, watch-only isolation')

        def snapshot(name):
            # Different snapshots can share a Berkeley DB file ID. Give each
            # copy its own database environment, including its cache and logs.
            folder = backup_dir/name
            folder.mkdir(mode=0o700)
            path = folder/'wallet.dat'
            assert not path.exists()
            owner.backupwallet(str(path))
            assert path.is_file() and path.stat().st_size > 0 and not path.stat().st_mode & 0o077

        def derive(internal, number, seed):
            addr = owner.getrawchangeaddress() if internal else owner.getnewaddress()
            info = owner.getaddressinfo(addr)
            assert addr.startswith('meglabitreg:') and info['hdseedid'] == seed
            assert_equal(info['hdkeypath'], f"m/0'/{int(internal)}'/{number}'")
            return addr

        first = derive(False, 0, before)
        snapshot('before.dat')
        change = derive(True, 0, before)
        owner.importprivkey(local_key, 'disposable', False)
        assert owner.getaddressinfo(imported)['ismine']
        assert owner.dumpprivkey(imported) == local_key
        assert_raises_rpc_error(-5, 'Already have this key', owner.sethdseed, True, local_key)
        assert owner.getwalletinfo()['hdseedid'] == before
        del local_key, material, wrong, invalid
        snapshot('imported.dat')
        owner.sethdseed(True)
        after = owner.getwalletinfo()['hdseedid']
        assert after != before
        rotated = derive(False, 0, after)
        snapshot('current.dat')
        self.log.info('PASS receive and change paths, imported key, duplicate refusal and fresh seed')

        amounts = {first: Decimal('1.00000001'), change: Decimal('0.50000002'),
                   imported: Decimal('2.00000003'), rotated: Decimal('3.00000004')}
        for address in amounts:
            view.importaddress(address, '', False)
        payment = payer.sendmany('', amounts)
        self.sync_mempools(wait=0.05)
        payer.generatetoaddress(1, miner)
        self.sync_blocks(wait=0.05)
        total = sum(amounts.values())
        assert_equal(owner.getbalance(), total)
        assert_equal(view.getbalance('*', 1, True), total)
        coins = owner.listunspent()
        assert_equal(len(coins), 4)
        assert all(c['txid'] == payment and amounts[c['address']] == c['amount'] for c in coins)
        refs = [dict(txid=payment, vout=c['vout']) for c in coins]
        target = payer.getnewaddress()
        fee = Decimal('0.00001000')
        raw = payer.createrawtransaction(refs, {target: total-fee})
        assert not view.signrawtransactionwithwallet(raw)['complete']
        restore.unloadwallet('view')
        self.log.info('PASS four confirmed outputs and watch-only tracking without signing')

        for name, known, expected, seed in [
                ('before.dat', {first, change}, '1.50000003', before),
                ('imported.dat', {first, change, imported}, '3.50000006', before),
                ('current.dat', set(amounts), '6.50000010', after)]:
            restore.loadwallet(name)
            wallet = restore.get_wallet_rpc(name)
            assert wallet.getwalletinfo()['hdseedid'] == seed
            assert_equal(wallet.rescanblockchain(0)['stop_height'], 111)
            assert_equal(wallet.getbalance(), Decimal(expected))
            assert_equal({c['address'] for c in wallet.listunspent()}, known)
            for address in amounts:
                assert wallet.getaddressinfo(address)['ismine'] == (address in known)
            result = wallet.signrawtransactionwithwallet(raw)
            assert result['complete'] == (len(known) == 4)
            if not result['complete']:
                missing = {c['vout'] for c in coins if c['address'] not in known}
                assert_equal({e['vout'] for e in result['errors']}, missing)
            self.log.info('PASS %s full rescan recovered %d outputs, %s MEGB', name, len(known), expected)
            restore.unloadwallet(name)

        # The default wallet keeps the legacy flat-file environment alive.
        # Opening a second snapshot must fail even after the first is unloaded.
        for name, dest in [('before.dat', 'old-copy.dat'), ('imported.dat', 'next-copy.dat')]:
            copyfile(backup_dir/name/'wallet.dat', backup_dir/dest)
        later = backup_dir/'next-copy.dat'
        digest = sha256(later.read_bytes()).digest()
        restore.loadwallet('old-copy.dat')
        for loaded in (True, False):
            if not loaded:
                restore.unloadwallet('old-copy.dat')
            for _ in range(2):
                assert_raises_rpc_error(-1, 'restore each backup in a separate directory',
                                        restore.loadwallet, 'next-copy.dat')
                assert 'next-copy.dat' not in restore.listwallets()
                assert sha256(later.read_bytes()).digest() == digest
        restore.loadwallet('old-copy.dat')
        assert_equal(restore.get_wallet_rpc('old-copy.dat').getbalance(), Decimal('1.50000003'))
        restore.unloadwallet('old-copy.dat')
        self.log.info('PASS duplicate snapshot refused during and after unload, bytes intact, original reopened')
        self.restart_node(2, self.extra_args[2] + ['-wallet=current.dat'])
        connect_nodes_bi(owner, restore)
        assert_equal(restore.getbalance(), total)
        assert restore.getwalletinfo()['hdseedid'] == after
        signed = restore.signrawtransactionwithwallet(raw)
        assert signed['complete']
        spend = restore.sendrawtransaction(signed['hex'])
        self.sync_mempools(wait=0.05)
        payer.generatetoaddress(1, miner)
        self.sync_blocks(wait=0.05)
        assert_equal(payer.getreceivedbyaddress(target), total-fee)
        assert_equal(restore.gettransaction(spend)['fee'], -fee)
        for node in (owner, restore):
            assert_equal(node.getbalance(), 0)
            assert_equal(node.gettransaction(spend)['confirmations'], 1)
        assert_equal(len({n.getbestblockhash() for n in self.nodes}), 1)
        self.log.info('PASS restored wallet restarted, spent all four outputs and confirmed 6.49999010 MEGB at height 112')


if __name__ == '__main__':
    WalletHistory().main()
