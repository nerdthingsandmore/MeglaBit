"""Verify the dedicated testnet gateway only on disposable, loopback-only nodes."""
import argparse
from contextlib import ExitStack
from hashlib import sha256
import base64
import hmac
import http.client
import io
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mainnet_gateway import CBlock, CTransaction, Stratum, m

TEST_GENESIS = '0fcb8de9538b6ed92fb5bc9c794b392e9d762b7d3753e7fa714fd17755f62a36'
PREFIX = 'meglabittest:'
MINING_METHODS = ('getblockchaininfo,getblockhash,getblocktemplate,getblockcount,'
                  'getbestblockhash,getblockheader,getrawtransaction,decoderawtransaction,submitblock')


class Node:
    def __init__(self, binaries, folder, mode, p2p, rpc):
        self.binaries, self.folder, self.mode = binaries, folder, mode
        self.p2p, self.rpc = p2p, rpc
        self.options = [f'-datadir={folder}', f'-rpcport={rpc}']
        if mode:
            self.options.append(mode)
        self.log = folder/'console.log'
        folder.mkdir()
        self.process = None

    def call(self, method, *args, wallet=False):
        cmd = [self.binaries/'meglabit-cli', *self.options]
        if wallet:
            cmd.append('-rpcwallet=trial')
        cmd += [method, *map(str, args)]
        reply = subprocess.check_output(cmd, text=True, timeout=12).strip()
        if not reply:
            return None
        try:
            return json.loads(reply)
        except json.JSONDecodeError:
            return reply

    def start(self, stack, enable_wallet=False):
        log = stack.enter_context(self.log.open('w'))
        cmd = [self.binaries/'meglabitd', *self.options, f'-port={self.p2p}',
               f'-bind=127.0.0.1:{self.p2p}', '-connect=0', '-dnsseed=0', '-discover=0',
               '-listenonion=0', '-upnp=0', '-natpmp=0', '-dbcache=32', '-maxmempool=32',
               '-par=1', '-maxtipage=2147483647', '-printtoconsole']
        if not enable_wallet:
            cmd.append('-disablewallet=1')
        self.process = subprocess.Popen(cmd, stdout=log, stderr=log)
        stack.callback(stop, self.process)
        subprocess.run([self.binaries/'meglabit-cli', *self.options, '-rpcwait', 'getblockcount'],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)


def rpc_status(port, method, credential):
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=4)
    try:
        token = base64.b64encode(credential.encode()).decode()
        conn.request('POST', '/', json.dumps({'id':'qa', 'method':method, 'params':[]}),
                     {'Content-Type':'application/json', 'Authorization':'Basic '+token})
        response = conn.getresponse()
        response.read()
        return response.status
    finally:
        conn.close()


def inspect_job(client, job, address_script, node):
    coinbase = CTransaction()
    data = bytes.fromhex(job[2])+client.extra1+bytes(client.extra2)+bytes.fromhex(job[3])
    coinbase.deserialize(io.BytesIO(data))
    coinbase.rehash()
    assert len(coinbase.vout)==1
    assert coinbase.vout[0].nValue==2500000000
    assert coinbase.vout[0].scriptPubKey==address_script
    assert job[4]==[] and job[6]=='1b019999'
    notified = bytes.fromhex(job[1])
    previous = int.from_bytes(b''.join(notified[i:i+4][::-1] for i in range(0,32,4)), 'little')
    assert f'{previous:064x}'==TEST_GENESIS
    block = CBlock()
    block.nVersion = int(job[5],16)
    block.hashPrevBlock = previous
    block.nTime = int(job[7],16)
    block.nBits = int(job[6],16)
    block.vtx = [coinbase]
    block.hashMerkleRoot = block.calc_merkle_root()
    assert node.call('getblocktemplate',json.dumps({'mode':'proposal','data':block.serialize().hex()})) is None


def run(build, gateway, proof, work):
    assert os.geteuid()!=0 and [name for _,name in socket.if_nameindex()]==['lo']
    os.umask(0o077)
    work.mkdir(mode=0o700)
    ports = iter(m.ports(9))
    configs = (('test-a','-meglabit-testnet','meglabittest'),
               ('test-b','-meglabit-testnet','meglabittest'),('reg','-regtest','regtest'),('main','','main'))
    nodes = [Node(build/'src',work/name,mode,next(ports),next(ports)) for name,mode,_ in configs]
    a,b,reg,main = nodes
    (main.folder/'mainnet.proof').write_bytes(proof.read_bytes())
    user = 'trialpool'
    password = secrets.token_urlsafe(24)
    salt = secrets.token_hex(16)
    digest = hmac.new(salt.encode(),password.encode(),'sha256').hexdigest()
    for node,(_,_,chain) in zip(nodes,configs):
        (node.folder/'meglabit.conf').write_text(
            f'[{chain}]\nrpcauth={user}:{salt}${digest}\nrpcwhitelistdefault=0\n'
            f'rpcwhitelist={user}:{MINING_METHODS}\n')
    port = next(ports)
    logs = work/'pool-logs'
    logs.mkdir()
    with ExitStack() as stack:
        for node in nodes:
            node.start(stack,enable_wallet=node is not b)
        a.call('addnode',f'127.0.0.1:{b.p2p}','onetry')
        m.wait(lambda:any(p['version']>0 for p in a.call('getpeerinfo')),'testnet handshake')
        assert a.call('getblockhash',0)==TEST_GENESIS
        assert not a.call('getblockchaininfo')['initialblockdownload']
        for node in (a,reg,main):
            node.call('createwallet','trial')
        addresses = [a.call('getnewaddress',wallet=True) for _ in range(3)]
        foreign = [node.call('getnewaddress',wallet=True) for node in (reg,main)]
        assert all(addr.startswith(PREFIX) for addr in addresses)
        scripts = {address: bytes.fromhex(a.call('validateaddress',address)['scriptPubKey'])
                   for address in addresses}
        credential = user+':'+password
        assert rpc_status(a.rpc,'getblockchaininfo',credential)==200
        assert rpc_status(a.rpc,'getwalletinfo',credential)==403
        assert rpc_status(a.rpc,'getblockchaininfo',user+':wrong')==401
        base = {'bchaddress':addresses[0], 'poolfee':0, 'btcsig':'MEGB Testnet QA',
                'serverurl':[f'127.0.0.1:{port}'], 'blockpoll':250, 'nonce1length':4,
                'nonce2length':4, 'mindiff':1, 'startdiff':1, 'maxdiff':1, 'maxclients':24,
                'version_mask':'1fffe000','logdir':str(logs)}

        def profile(label, backend, **settings):
            file=work/f'{label}.json'
            data=dict(base,btcd=[{'url':f'127.0.0.1:{backend.rpc}', 'auth':user,
                                  'pass':password,'notify':False}])
            data.update(settings)
            file.write_text(json.dumps(data))
            return file

        def command(label, config, solo=True):
            sockdir=f'/tmp/megt-{label}-{secrets.token_hex(4)}'
            return [gateway, *(['-B'] if solo else []), '-l','5','-n',f'megt-{label}',
                    '-c',config,'-s',sockdir]

        def start_gateway(resources,label,backend):
            log_path=work/f'pool-{label}.log'
            log=resources.enter_context(log_path.open('w'))
            process=subprocess.Popen(command(label,profile(label,backend)),stdout=log,
                                     stderr=log,stdin=subprocess.DEVNULL)
            resources.callback(stop,process)
            return process,log_path

        with ExitStack() as pool:
            process,_=start_gateway(pool,'testnet',a)
            def listening():
                assert process.poll() is None
                try:
                    with socket.create_connection(('127.0.0.1',port),timeout=.5):
                        return True
                except OSError:
                    return False
            m.wait(listening,'loopback testnet Stratum endpoint',40)
            for i,addr in enumerate(addresses[1:]):
                client=Stratum(port)
                try:
                    client.subscribe()
                    job=client.authorize(addr+'.rig-'+str(i),True)
                    inspect_job(client,job,scripts[addr],a)
                    assert scripts[addr]!=scripts[addresses[0]]
                finally:
                    client.close()
            for worker in [*foreign,'rig01',addresses[1][len(PREFIX):],
                           addresses[1]+'.rig/forbidden',addresses[1]+'.']:
                client=Stratum(port)
                try:
                    client.subscribe()
                    client.authorize(worker,False)
                finally:
                    client.close()
        for label,backend in [('regtest',reg),('mainnet',main)]:
            with ExitStack() as pool:
                _,log=start_gateway(pool,label,backend)
                m.wait(lambda:'Refusing backend with wrong MEGB testnet identity' in log.read_text(),
                       label+' backend rejection',15)
                assert 'generator ready' not in log.read_text()
        for label,solo,settings,error in [
            ('fee',True,{'poolfee':1},'requires solo mode, zero fee'),
            ('pooled',False,{},'requires solo mode, zero fee'),
            ('foreign-payout',True,{'bchaddress':foreign[1]},'complete testnet bootstrap address'),
        ]:
            out=subprocess.run(command(label,profile(label,a,**settings),solo),capture_output=True,text=True,timeout=10)
            assert out.returncode and error in out.stdout+out.stderr
        assert all(node.call('getblockcount')==0 for node in nodes)
    result={'testnet_genesis':TEST_GENESIS,'accepted_height_one_proposals':2,'foreign_worker_checks':2,
            'total_worker_refusals':6,'foreign_backend_refusals':2,'unsafe_configuration_refusals':3,
            'restricted_mining_rpc_verified':True,'wallet_rpc_denied':True,'rewarded_blocks_created':0,
            'loopback_only':True,'hardware_tested':False}
    (work/'RESULT.json').write_text(json.dumps(result,indent=2)+'\n')
    print('PASS: testnet Stratum jobs, miner-specific payouts, restricted RPC and foreign-network refusals.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('build','gateway','mainnet-proof','work'):
        parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args()
    run(args.build.resolve(),args.gateway.resolve(),args.mainnet_proof.resolve(),args.work.resolve())
