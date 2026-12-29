import os
import json
import subprocess
from decimal import Decimal
from pathlib import Path
from index import Index
from explorer import export

class Reader:
    def __getattr__(self, method):
        def rpc(*args):
            value = subprocess.check_output([
                '/opt/meglabit/regional/meglabit-cli', '-regtest',
                '-datadir=/var/lib/megb-render', '-rpcport=29543',
                '-rpccookiefile=' + os.environ['CREDENTIALS_DIRECTORY'] + '/reader',
                '-rpcclienttimeout=5', method, *map(str, args)
            ], text=True, timeout=10).strip()
            if method in ('getbestblockhash', 'getblockhash'):
                return value
            return json.loads(value, parse_float=Decimal)
        return rpc

node = Reader()
if not node.getconnectioncount() or node.getblockcount() < 106:
    raise RuntimeError('Waiting for regional sync')
path = Path('/var/lib/megb-render/snapshot.sqlite')
dest = Path('/var/cache/megb-page/index.html')
idx = Index(path)
try:
    tip = idx.sync(node)
finally:
    idx.db.close()
pending = dest.with_name(".pending.html")
export(path, pending)
pending.chmod(0o644)
pending.replace(dest)
print('Updated', tip)
