"""Provision an RPC reader in a new private directory without printing the key."""
import hashlib
import hmac
import os
from pathlib import Path
import secrets
import sys

METHODS = 'getblockchaininfo,getblockhash,getblockheader,getpeerinfo'


def provision(directory):
    directory.mkdir(mode=0o700)
    password, salt = secrets.token_hex(32), secrets.token_hex(16)
    digest = hmac.new(salt.encode(), password.encode(), hashlib.sha256).hexdigest()
    with (directory/'observer').open('x') as f:
        f.write('observer:'+password)
    # Retain the existing cookie administrator. The observer is the only named user.
    with (directory/'reader.conf').open('x') as f:
        f.write(f'rpcauth=observer:{salt}${digest}\nrpcwhitelist=observer:{METHODS}\n'
                'rpcwhitelistdefault=0\n')


if __name__ == '__main__':
    os.umask(0o077)
    provision(Path(sys.argv[1]))
