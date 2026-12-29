"""New Jersey regtest preflight. A disposable peer reads blocks, then disconnects."""
from contextlib import contextmanager
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

GENESIS = '7a6e4d7e0a7c97071c2ca945dc5a9be1e8f476171eabdd819b2af84ba1636c39'
TX = '80658dfeab42b4f849fadf4eb664ce488ef01256dfaf3098f29c43c8d201de63'


@contextmanager
def run(folder, data, sync=False):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    args = ['-regtest', '-datadir='+str(data), '-rpcport='+str(port)]

    def rpc(*params):
        result = subprocess.check_output([folder/'meglabit-cli', *args, *map(str, params)],
                                         timeout=8, text=True, stderr=subprocess.DEVNULL).strip()
        try:
            return json.loads(result)
        except ValueError:
            return result

    peer = '127.0.0.1:29444' if sync else '0'
    proc = subprocess.Popen([folder/'meglabitd', *args, '-listen=0', '-connect='+peer, '-server=1',
                             '-rpcbind=127.0.0.1', '-rpcallowip=127.0.0.1', '-discover=0',
                             '-dnsseed=0', '-listenonion=0', '-printtoconsole=0'])
    try:
        for _ in range(180):
            if proc.poll() is not None:
                raise RuntimeError('early exit')
            try:
                if rpc('getblockcount') >= 107:
                    break
            except subprocess.CalledProcessError:
                pass
            time.sleep(.25)
        else:
            raise TimeoutError('regional chain unavailable')
        assert rpc('getblockhash', 0) == GENESIS
        yield rpc
        rpc('stop')
        assert proc.wait(timeout=30) == 0
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def drill(old, new, data):
    debug = data/'regtest/debug.log'
    previous = None
    for stage, build in [('original', old), ('candidate', new), ('rollback', old)]:
        with run(build, data, stage == 'original') as rpc:
            cursor = debug.stat().st_size
            genesis = rpc('getblock', GENESIS, 2)
            assert genesis['height'] == 0 and len(genesis['tx']) == 1
            payment = rpc('getblock', rpc('getblockhash', 102), 2)
            assert any(tx['txid'] == TX and tx['fee'] > 0 for tx in payment['tx'])
            info = rpc('getblockchaininfo')
            assert info['chain'] == 'regtest' and info['headers'] == info['blocks']
            assert rpc('verifychain', 4, 0) is True
            view = (genesis, payment, info['bestblockhash'], info['chainwork'], rpc('gettxoutsetinfo')['hash_serialized_3'])
            if previous is not None:
                assert previous == view, 'block, fee, work or UTXO result changed'
            previous = view
        missing = b'UndoReadFromDisk: no undo data available' in debug.read_bytes()[cursor:]
        print(stage, 'height', info['blocks'], 'utxo', view[-1], 'missing undo log', missing, flush=True)
        if stage == 'candidate':
            assert not missing, 'candidate logged a missing undo record'


if __name__ == '__main__':
    if not __debug__:
        sys.exit('Assertions required')
    with tempfile.TemporaryDirectory() as tmp:
        drill(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(tmp))
