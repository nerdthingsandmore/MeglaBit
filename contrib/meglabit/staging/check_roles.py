"""Local-only RPC role tests on fresh, disposable wallet-free instances."""
import base64
import hashlib
import hmac
import http.client
import json
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

roles = {'pool': ['getblocktemplate', 'submitblock', 'getbestblockhash'],
         'indexer': ['getblockhash', 'getblock', 'getbestblockhash'],
         'observer': ['getblockchaininfo', 'getnetworkinfo', 'getpeerinfo'],
         'unassigned': []}
passwords = {role: secrets.token_hex(32) for role in roles}
with socket.socket() as sock:
    sock.bind(('127.0.0.1', 0))
    port = sock.getsockname()[1]


def call(user, request, expected=200, wrong=False):
    auth = user + ':' + ('wrong' if wrong else passwords[user])
    client = http.client.HTTPConnection('127.0.0.1', port, timeout=3)
    client.request('POST', '/', json.dumps(request),
                   {'Authorization': 'Basic '+base64.b64encode(auth.encode()).decode(),
                    'Content-Type': 'application/json'})
    response = client.getresponse()
    data = response.read()
    client.close()
    if response.status != expected:
        raise RuntimeError((user, request, response.status, expected))
    if expected == 200:
        obj = json.loads(data)
        if obj['error']:
            raise RuntimeError(obj['error'])
        return obj['result']


def rpc(method, *args):
    return dict(method=method, params=list(args), id=1)


with tempfile.TemporaryDirectory() as tmp:
    config = ['regtest=1', 'server=1', 'listen=0', 'dnsseed=0',
              'listenonion=0', 'discover=0', 'rpcwhitelistdefault=1', '[regtest]', 'connect=0',
              'rpcbind=127.0.0.1', 'rpcallowip=127.0.0.1', f'rpcport={port}']
    for user, methods in roles.items():
        salt = secrets.token_hex(16)
        digest = hmac.new(salt.encode(), passwords[user].encode(), hashlib.sha256).hexdigest()
        config.append(f'rpcauth={user}:{salt}${digest}')
        if methods:
            config.append('rpcwhitelist='+user+':'+','.join(methods))
    Path(tmp, 'meglabit.conf').write_text('\n'.join(config)+'\n')
    for run in range(2):
        with tempfile.TemporaryFile() as log:
            process = subprocess.Popen([sys.argv[1], '-datadir='+tmp], stdout=log, stderr=log)
            try:
                debug = Path(tmp, 'regtest/debug.log')
                for _ in range(200):
                    if process.poll() is not None:
                        log.seek(0)
                        errors = [line[:200] for line in log.read().decode().splitlines() if 'Error:' in line and 'auth' not in line]
                        raise RuntimeError('startup failed', errors)
                    if debug.exists() and debug.read_text().count('Done loading') > run:
                        break
                    time.sleep(0.05)
                else:
                    raise RuntimeError('timeout')
                tip = call('pool', rpc('getbestblockhash'))
                if call('indexer', rpc('getblockhash', 0)) != tip:
                    raise RuntimeError('genesis mismatch')
                if call('observer', rpc('getblockchaininfo'))['chain'] != 'regtest':
                    raise RuntimeError('wrong chain')
                for user in roles:
                    call(user, rpc('stop'), 403)
                    call(user, rpc('getwalletinfo'), 403)
                call('pool', rpc('getbestblockhash'), 401, wrong=True)
                call('pool', rpc('getblock', tip), 403)
                call('indexer', rpc('submitblock', '00'), 403)
                call('observer', rpc('getblocktemplate'), 403)
                call('unassigned', rpc('getbestblockhash'), 403)
                call('pool', [rpc('getbestblockhash'), rpc('stop')], 403)
                print('Allowed methods, denied roles, mixed batch, bad password passed', run+1)
            finally:
                if process.poll() is None:
                    process.terminate()
                process.wait(timeout=20)
            if process.returncode:
                raise RuntimeError(process.returncode)
