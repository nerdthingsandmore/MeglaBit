"""Check access on an isolated temporary wallet-free node before deployment."""
from pathlib import Path
import base64
import http.client
import json
import socket
import subprocess
import sys
import tempfile
import time
from watch_auth import provision
from watch import GENESIS


def call(port, key, method, args=(), expected=200):
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=3)
    try:
        auth = 'Basic '+base64.b64encode(key).decode()
        conn.request('POST', '/', json.dumps(dict(method=method, params=args, id=1)),
                     {'Authorization': auth, 'Content-Type': 'application/json'})
        reply = conn.getresponse()
        body = reply.read()
        if reply.status == 500 and json.loads(body)['error']['code'] == -28:
            raise ConnectionError('warming up')
        assert reply.status == expected, (method, reply.status)
        if expected == 200:
            result = json.loads(body)
            assert result['error'] is None
            return result['result']
    finally:
        conn.close()


def check(root, exe):
    provision(root/'auth')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    node = subprocess.Popen([exe, '-regtest', '-datadir='+str(root),
                             '-conf='+str(root/'auth/reader.conf'), '-listen=0',
                             '-connect=0', '-dnsseed=0', '-discover=0', '-listenonion=0',
                             '-rpcbind=127.0.0.1', '-rpcallowip=127.0.0.1',
                             '-rpcport='+str(port), '-printtoconsole=0'])
    try:
        key = (root/'auth/observer').read_bytes()
        for _ in range(100):
            assert node.poll() is None
            try:
                assert call(port, key, 'getblockchaininfo')['chain'] == 'regtest'
                break
            except ConnectionError:
                time.sleep(.1)
        else:
            raise TimeoutError('RPC startup')
        assert call(port, key, 'getblockhash', [0]) == GENESIS
        assert call(port, key, 'getblockheader', [GENESIS])['height'] == 0
        assert call(port, key, 'getpeerinfo') == []
        call(port, b'observer:invalid', 'getpeerinfo', expected=401)
        for method in ('stop', 'addnode', 'submitblock', 'getblocktemplate', 'getnetworkinfo'):
            call(port, key, method, expected=403)
        cookie = (root/'regtest/.cookie').read_bytes().strip()
        assert call(port, cookie, 'getnetworkinfo')['version'] > 0
        call(port, cookie, 'stop')
        assert node.wait(timeout=30) == 0
        print('PASS four read methods, incorrect credential, five exclusions and operator access')
    finally:
        if node.poll() is None:
            node.kill()
            node.wait()


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    with tempfile.TemporaryDirectory() as temp:
        check(Path(temp), sys.argv[1])
