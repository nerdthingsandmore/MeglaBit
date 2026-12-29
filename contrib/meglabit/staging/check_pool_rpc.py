"""Temporary wallet-free peer. Read template jobs only on private MeglaBit regtest."""
import base64
import hashlib
import hmac
import http.client
import json
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

GENESIS = '7a6e4d7e0a7c97071c2ca945dc5a9be1e8f476171eabdd819b2af84ba1636c39'
METHODS = 'getblockchaininfo,getblockhash,getblocktemplate,getconnectioncount'
if not __debug__:
    sys.exit("Assertions required")


def call(port, password, method, params=(), status=200):
    auth = base64.b64encode(('trial:'+password).encode()).decode()
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=8)
    try:
        conn.request('POST', '/', json.dumps(dict(id=1, method=method, params=params)),
                     {'Authorization': 'Basic '+auth, 'Content-Type': 'application/json'})
        reply = conn.getresponse()
        body = reply.read()
        if reply.status == 500 and json.loads(body)['error']['code'] == -28:
            raise ConnectionError('warming up')
        assert reply.status == status, (method, reply.status)
        if status == 200:
            data = json.loads(body)
            assert data['error'] is None
            return data['result']
    finally:
        conn.close()


def run(directory, exe, expected, height):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    previous = None
    for cycle in range(2):
        password, salt = secrets.token_hex(32), secrets.token_hex(16)
        digest = hmac.new(salt.encode(), password.encode(), hashlib.sha256).hexdigest()
        conf = directory/'trial.conf'
        conf.write_text(f'rpcauth=trial:{salt}${digest}\nrpcwhitelist=trial:{METHODS}\nrpcwhitelistdefault=1\n')
        command = [exe, '-regtest', '-datadir='+str(directory), '-conf='+str(conf),
                   '-server=1', '-rpcbind=127.0.0.1', '-rpcallowip=127.0.0.1',
                   '-rpcport='+str(port), '-listen=0', '-listenonion=0', '-discover=0',
                   '-dnsseed=0', '-dbcache=64', '-maxmempool=32', '-printtoconsole=0',
                   '-connect=127.0.0.1:29444', '-connect=127.0.0.1:29541',
                   '-connect=127.0.0.1:29542']
        node = subprocess.Popen(command)
        try:
            deadline = time.monotonic()+90
            while time.monotonic() < deadline:
                assert node.poll() is None
                try:
                    info = call(port, password, 'getblockchaininfo')
                    peers = call(port, password, 'getconnectioncount')
                    if peers == 3 and info['bestblockhash'] == expected:
                        break
                except ConnectionError:
                    pass
                time.sleep(.5)
            else:
                raise TimeoutError('three synchronized connections required')
            assert info['chain'] == 'regtest' and info['blocks'] == height
            assert call(port, password, 'getblockhash', [0]) == GENESIS
            call(port, previous or 'incorrect', 'getblockchaininfo', status=401)
            for method in ('stop', 'submitblock', 'getwalletinfo', 'getpeerinfo'):
                call(port, password, method, status=403)
            job = call(port, password, 'getblocktemplate')
            assert job['previousblockhash'] == expected and job['height'] == height+1
            assert job['bits'] == '207fffff'
            assert int(job['target'],16) == 0x7fffff << (8*29)
            assert job['coinbasevalue'] == 2500000000 + sum(tx['fee'] for tx in job['transactions'])
            print(json.dumps(dict(cycle=cycle+1, peers=peers, methods=METHODS,
                                  denied_methods=4, rejected='old key' if previous else 'bad key',
                                  height=job['height'], tip=expected, bits=job['bits'],
                                  rules=job.get('rules'), reward=job['coinbasevalue'])), flush=True)
            previous = password
        finally:
            node.terminate()
            try:
                assert node.wait(timeout=45) == 0
            except subprocess.TimeoutExpired:
                node.kill()
                node.wait()
                raise
        with socket.socket() as sock:
            assert sock.connect_ex(('127.0.0.1', port)) != 0


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp:
        run(Path(temp), sys.argv[1], sys.argv[2], int(sys.argv[3]))
