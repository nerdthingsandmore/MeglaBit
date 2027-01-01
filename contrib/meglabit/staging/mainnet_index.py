"""Build and query the offline mainnet explorer preflight index over local RPC."""
import argparse
from base64 import b64encode
from contextlib import closing
from decimal import Decimal
from http.client import HTTPConnection, HTTPException
import json
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from history import History, MAINNET, Observation, read

COMMITMENT = '2ca91a9fe3b945e0757cc8ad1ec3b90b703a7e32fb0733cfd62543e6fddce838'
RPC_LIMIT = 64 * 1024 * 1024


class LocalReader:
    def __init__(self, port, credentials):
        if not 1 <= port <= 65535:
            raise ValueError('Invalid local RPC port')
        credential = credentials.read_bytes().strip()
        if not 0 < len(credential) <= 512 or b':' not in credential or b'\n' in credential:
            raise ValueError('Invalid local RPC credential')
        self.port = port
        self.auth = 'Basic '+b64encode(credential).decode('ascii')

    def _rpc(self, method, params=()):
        with closing(HTTPConnection('127.0.0.1',self.port,timeout=8)) as connection:
            request = dict(jsonrpc='1.0',id='explorer',method=method,params=list(params))
            connection.request('POST','/',json.dumps(request),
                               {'Authorization':self.auth,'Content-Type':'application/json'})
            response = connection.getresponse()
            if response.status != 200:
                raise RuntimeError(f'Explorer RPC {method} failed')
            raw = response.read(RPC_LIMIT+1)
            if len(raw)>RPC_LIMIT:
                raise RuntimeError('Explorer RPC response exceeds preflight limit')
        result = json.loads(raw,parse_float=Decimal)
        if result['id']!='explorer' or result['error'] is not None:
            raise RuntimeError(f'Explorer RPC {method} returned an invalid reply')
        return result['result']

    def observe(self):
        info = self._rpc('getblockchaininfo')
        if (info['chain']!='main' or info['cashaddr_prefix']!=MAINNET.prefix or
                info['chain_commitment_sha256']!=COMMITMENT or self.getblockhash(0)!=MAINNET.genesis):
            raise ValueError('RPC backend is not the committed MeglaBit mainnet')
        if info['initialblockdownload'] is not False:
            raise RuntimeError('Mainnet backend is still synchronizing')
        height,tip = info['blocks'],info['bestblockhash']
        if type(height) is not int or height<0 or not re.fullmatch('[0-9a-f]{64}',tip):
            raise RuntimeError('Invalid mainnet height or tip')
        return Observation(MAINNET.genesis,height,tip,int(time.time()),frozenset())

    def getblockhash(self, height):
        return self._rpc('getblockhash',(height,))

    def getblockcount(self):
        return self._rpc('getblockcount')

    def getbestblockhash(self):
        return self._rpc('getbestblockhash')

    def getblock(self, digest, verbosity):
        return self._rpc('getblock',(digest,verbosity))


def update(path, node):
    node.observe()
    index = History(path,network=MAINNET)
    with closing(index.db):
        digest = index.sync(node)
    observation = node.observe()
    if digest!=observation.tip:
        raise RuntimeError('The chain tip changed after indexing; rerun the refresher')
    return observation


def publish_observation(path, state):
    record = dict(genesis=state.genesis, height=state.height, tip=state.tip, observed=state.observed)
    with NamedTemporaryFile(mode='w', dir=path.parent, prefix='.observation-', delete=False) as stream:
        pending = Path(stream.name)
        try:
            json.dump(record,stream)
            stream.write('\n')
            stream.flush()
            pending.chmod(0o644)
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rpc-port',type=int,default=19332)
    parser.add_argument('--rpc-auth-file',type=Path,required=True)
    parser.add_argument('--index',type=Path,required=True)
    parser.add_argument('--observation-output',type=Path)
    parser.add_argument('--query',action='append',default=[])
    args = parser.parse_args()
    try:
        node = LocalReader(args.rpc_port,args.rpc_auth_file)
        state = update(args.index,node)
        if args.observation_output:
            publish_observation(args.observation_output,state)
        output = {'network':MAINNET.prefix,'genesis':state.genesis,'height':state.height,
                  'tip':state.tip,'observed':state.observed,'queries':{}}
        for route in args.query:
            status, body = read(args.index,state,route,network=MAINNET)
            output['queries'][route] = {'status':status,'body':body}
        print(json.dumps(output,indent=2))
    except (ValueError,OSError,RuntimeError,HTTPException,KeyError) as error:
        parser.exit(1,f'Explorer preflight failed: {error}\n')


if __name__=='__main__':
    main()
