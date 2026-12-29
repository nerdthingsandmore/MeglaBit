"""Sync a disposable node through exactly one private staging seed."""
from contextlib import contextmanager
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import time

BIN = Path('/opt/meglabit/regional')
PORTS = {'nj': 29444, 'eu': 29541, 'sg': 29542}
GENESIS = '7a6e4d7e0a7c97071c2ca945dc5a9be1e8f476171eabdd819b2af84ba1636c39'
ANCHOR = '4858122771e4c8c719130be88242a8b1c8be95f17d2e7e1609f0a2baf8fad7cf'


@contextmanager
def node(region):
    with tempfile.TemporaryDirectory(prefix='megb-seed-') as folder:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        args = ['-regtest', '-datadir='+folder, '-rpcport='+str(port)]
        target = '127.0.0.1:'+str(PORTS[region])
        proc = subprocess.Popen([BIN/'meglabitd', *args, '-rpcbind=127.0.0.1',
                                 '-rpcallowip=127.0.0.1', '-listen=0', '-listenonion=0',
                                 '-discover=0', '-dnsseed=0', '-dns=0', '-connect='+target,
                                 '-dbcache=64', '-maxmempool=32', '-printtoconsole=0'])

        def rpc(method, *params):
            data = subprocess.check_output([BIN/'meglabit-cli', *args, '-rpcclienttimeout=6',
                                            method, *map(str, params)], text=True, timeout=9,
                                           stderr=subprocess.DEVNULL).strip()
            try:
                return json.loads(data)
            except ValueError:
                return data

        try:
            yield proc, rpc, target
            rpc('stop')
            assert proc.wait(timeout=20) == 0
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def check(region, network, on_block=None):
    """Use a single peer. Only advance a known private fixture on explicit request."""
    if not __debug__:
        raise RuntimeError('Assertions required')
    assert network['genesis'] == GENESIS and 107 <= network['height'] < 1000
    started = time.monotonic()
    with node(region) as (proc, rpc, target):
        while time.monotonic()-started < 45:
            assert proc.poll() is None
            try:
                if rpc('getbestblockhash') == network['tip']:
                    break
            except subprocess.CalledProcessError:
                pass
            time.sleep(.2)
        else:
            raise TimeoutError('Single-seed sync failed')
        elapsed = round(time.monotonic()-started, 3)
        info = rpc('getblockchaininfo')
        assert info['chain'] == 'regtest' and info['blocks'] == info['headers'] == network['height']
        assert rpc('getblockhash', 0) == GENESIS and rpc('getblockhash', 107) == ANCHOR
        peer, = rpc('getpeerinfo')
        assert peer['addr'] == target and not peer['inbound'] and peer['lastrecv'] > 0
        assert rpc('gettxoutsetinfo')['hash_serialized_3'] == network['utxo']
        assert rpc('verifychain', 4, 0) is True
        result = dict(seed=region, height=info['blocks'], tip=info['bestblockhash'],
                      utxo=network['utxo'], seconds=elapsed, peers=1)
        if on_block is not None:
            # Only the disposable client generates. Reuse the known regtest payout at 107.
            assert callable(on_block) and region in ('eu', 'sg') and rpc('getrawmempool') == []
            coinbase, = rpc('getblock', ANCHOR, 2)['tx']
            payout, = coinbase['vout'][0]['scriptPubKey']['addresses']
            assert payout.startswith('meglabitreg:')
            assert rpc('getbestblockhash') == network['tip']
            digest, = rpc('generatetoaddress', 1, payout)
            block = rpc('getblock', digest)
            assert block['previousblockhash'] == network['tip'] and len(block['tx']) == 1
            assert block['height'] == info['blocks'] + 1
            result['generated'] = digest
            on_block(digest)
        return result
