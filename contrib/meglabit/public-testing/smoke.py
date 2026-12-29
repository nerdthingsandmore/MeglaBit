#!/usr/bin/env python3
"""Disposable loopback regtest: payments, restart and encrypted backup recovery."""
import argparse
import base64
from decimal import Decimal
import http.client
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import time

GENESIS = '7a6e4d7e0a7c97071c2ca945dc5a9be1e8f476171eabdd819b2af84ba1636c39'


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def wait_for(check, label, timeout=90):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        try:
            if check():
                return
        except (OSError, RuntimeError, http.client.HTTPException, json.JSONDecodeError):
            pass
        time.sleep(0.1)
    raise RuntimeError('Timed out waiting for '+label)


def free_ports(count):
    sockets=[]
    try:
        for _ in range(count):
            sock=socket.socket()
            sock.bind(('127.0.0.1',0))
            sockets.append(sock)
        return [sock.getsockname()[1] for sock in sockets]
    finally:
        for sock in sockets:
            sock.close()


class Node:
    def __init__(self, binary, folder, wallet, ports, peer=None, load=False):
        self.binary=binary
        self.folder=folder
        self.wallet=wallet
        self.p2p,self.rpc_port=ports
        self.peer=peer
        self.load=load
        self.process=None
        self.log=None

    def start(self):
        self.folder.mkdir(mode=0o700,exist_ok=True)
        config=self.folder/'meglabit.conf'
        if not config.exists():
            config.write_text('# Disposable local test only.\n')
        command=[str(self.binary),'-regtest','-daemon=0','-server=1',
                 '-datadir='+str(self.folder),'-conf='+str(config),
                 '-port='+str(self.p2p),'-rpcport='+str(self.rpc_port),
                 '-rpcbind=127.0.0.1','-rpcallowip=127.0.0.1',
                 '-dnsseed=0','-discover=0','-listenonion=0','-upnp=0','-natpmp=0',
                 '-fallbackfee=0.00001','-printtoconsole=0']
        if self.peer is None:
            command+=['-listen=1','-bind=127.0.0.1','-connect=0']
        else:
            command+=['-listen=0','-connect=127.0.0.1:'+str(self.peer)]
        if self.load:
            command+=['-wallet='+self.wallet]
        self.log=(self.folder/'process.log').open('ab')
        self.process=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=self.log,stderr=self.log)
        wait_for(lambda:self.process.poll() is None and self.call('getblockchaininfo')['chain']=='regtest', 'local node startup')
        require(self.call('getblockhash',[0])==GENESIS,'Unexpected test genesis')
        cookie=self.folder/'regtest/.cookie'
        require(stat.S_IMODE(cookie.stat().st_mode)==0o600,'RPC cookie is not owner-only')

    def call(self, method, params=None, wallet=False, expected_error=None):
        cookie=(self.folder/'regtest/.cookie').read_text().strip()
        connection=http.client.HTTPConnection('127.0.0.1',self.rpc_port,timeout=15)
        try:
            headers={'Content-Type':'application/json',
                     'Authorization':'Basic '+base64.b64encode(cookie.encode()).decode()}
            connection.request('POST','/wallet/'+self.wallet if wallet else '/',
                               json.dumps({'id':'local-test','method':method,'params':params or []}),headers)
            response=connection.getresponse()
            data=json.loads(response.read(),parse_float=Decimal)
        finally:
            connection.close()
        if expected_error is not None:
            require(data.get('error') and data['error']['code']==expected_error,'Expected wallet refusal missing')
            return
        require(not data.get('error'),'Local RPC failed for '+method)
        return data['result']

    def stop(self):
        if self.process is None:
            return
        try:
            if self.process.poll() is None:
                try:
                    self.call('stop')
                except (OSError, RuntimeError, http.client.HTTPException, json.JSONDecodeError):
                    self.process.terminate()
                try:
                    self.process.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=10)
        finally:
            if self.log:
                self.log.close()
            self.process=None



def check_cookie_failures(binary, work):
    require(Path('/dev/full').is_char_device(), 'Cookie I/O checks require Linux /dev/full')
    work.mkdir(mode=0o700)
    results={}
    for name, message in (('write','Unable to write cookie authentication file'),
                          ('publish','Unable to rename cookie authentication file')):
        folder=work/name
        folder.mkdir(mode=0o700)
        (folder/'meglabit.conf').write_text('# Disposable startup error test.\n')
        chain=folder/'regtest'
        chain.mkdir(mode=0o700)
        final=chain/'cookie-test'
        temporary=chain/'cookie-test.tmp'
        if name=='write':
            temporary.symlink_to('/dev/full')
        else:
            final.mkdir(mode=0o700)
            (final/'keep').write_text('keep')
        port=free_ports(1)[0]
        args=[str(binary),'-regtest','-daemon=0','-server=1','-disablewallet=1',
              '-datadir='+str(folder),'-listen=0','-connect=0','-dnsseed=0',
              '-listenonion=0','-discover=0','-rpcbind=127.0.0.1',
              '-rpcport='+str(port),'-rpccookiefile=cookie-test','-printtoconsole=1']
        output=folder/'process.log'
        with output.open('wb') as log:
            process=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=log,stderr=log)
            try:
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    raise RuntimeError('Cookie '+name+' failure was not refused')
                require(process.returncode!=0,'Node accepted cookie '+name+' failure')
            finally:
                if process.poll() is None:
                    process.terminate()
                    try: process.wait(timeout=20)
                    except subprocess.TimeoutExpired:
                        process.kill();process.wait(timeout=10)
        require(message in output.read_text(errors='replace'),'Expected cookie '+name+' error missing')
        if name=='write':
            require(not final.exists() and not final.is_symlink(),'Unwritten cookie was published')
            require(not temporary.exists() and not temporary.is_symlink(),'Failed temporary cookie was retained')
        else:
            require(final.is_dir() and (final/'keep').read_text()=='keep','Existing cookie destination was changed')
        results['cookie_'+name+'_failure_refused']=True
    print('PASS RPC cookie write and publication failures refused.')
    return results


def run(build, work):
    require(os.geteuid()!=0,'Run as a regular user')
    binary=build/'src/meglabitd'
    client=build/'src/meglabit-cli'
    require(all(p.is_file() and os.access(p,os.X_OK) for p in (binary,client)), 'Build the node and client first')
    # Never reuse, remove or import an existing test or wallet directory.
    work.mkdir(mode=0o700)
    cookie_checks=check_cookie_failures(binary,work/'cookie-errors')
    ports=free_ports(6)
    first=Node(binary,work/'node-a','alice',ports[:2])
    second=Node(binary,work/'node-b','bob',ports[2:4],peer=ports[0])
    restored=Node(binary,work/'node-restored','restored',ports[4:6],peer=ports[0],load=True)
    nodes=[first,second,restored]
    try:
        for node in (first,second):
            node.start()
            node.call('createwallet',[node.wallet])
            node.load=True
        wait_for(lambda:first.call('getconnectioncount')>=1,'local peer connection')
        connection=http.client.HTTPConnection('127.0.0.1',first.rpc_port,timeout=10)
        connection.request('POST','/',json.dumps({'id':1,'method':'getblockchaininfo','params':[]}),{'Content-Type':'application/json'})
        response=connection.getresponse()
        require(response.status==401,'RPC accepted an unauthenticated request')
        response.read()
        connection.close()
        mining=first.call('getnewaddress',wallet=True)
        require(mining.startswith('meglabitreg:'),'Wrong test address prefix')
        first.call('generatetoaddress',[101,mining])
        wait_for(lambda:second.call('getblockcount')==101,'local chain synchronization')
        passphrase=secrets.token_urlsafe(32)
        second.call('encryptwallet',[passphrase],wallet=True)
        receive=second.call('getnewaddress',wallet=True)
        backup=work/'DEMO-ONLY-encrypted-backup.dat'
        second.call('backupwallet',[str(backup)],wallet=True)
        payment=first.call('sendtoaddress',[receive,'1.00000000'],wallet=True)
        first.call('generatetoaddress',[1,mining])
        wait_for(lambda:second.call('getbalance',wallet=True)==Decimal('1'),'confirmed test payment')
        first.stop()
        second.stop()
        first.start()
        second.start()
        require(second.call('getbalance',wallet=True)==Decimal('1'),'Payment did not survive restart')
        second.stop()
        target=restored.folder/'regtest/wallets/restored'
        target.mkdir(mode=0o700,parents=True)
        shutil.copyfile(backup,target/'wallet.dat')
        (target/'wallet.dat').chmod(0o600)
        restored.start()
        wait_for(lambda:restored.call('getbalance',wallet=True)==Decimal('1'),'encrypted backup recovery')
        destination=first.call('getnewaddress',wallet=True)
        restored.call('sendtoaddress',[destination,'0.50000000'],wallet=True,expected_error=-13)
        restored.call('walletpassphrase',['incorrect-demo-passphrase',60],wallet=True,expected_error=-14)
        restored.call('walletpassphrase',[passphrase,60],wallet=True)
        returned=restored.call('sendtoaddress',[destination,'0.50000000'],wallet=True)
        wait_for(lambda:returned in first.call('getrawmempool'),'return payment relay')
        first.call('generatetoaddress',[1,mining])
        wait_for(lambda:restored.call('gettransaction',[returned],wallet=True)['confirmations']>=1,'return payment confirmation')
        tip=first.call('getbestblockhash')
        require(restored.call('getbestblockhash')==tip,'Peers disagree after recovery')
        restored.stop()
        restored.start()
        require(restored.call('getwalletinfo',wallet=True)['unlocked_until']==0,'Restored wallet did not relock')
        require(restored.call('gettransaction',[payment],wallet=True)['confirmations']>=2,'Recovered payment missing')
        require(restored.call('gettransaction',[returned],wallet=True)['confirmations']>=1,'Return payment missing after restart')
        cli=subprocess.run([str(client),'-regtest','-datadir='+str(first.folder),
                            '-rpcport='+str(first.rpc_port),'getblockcount'],
                           check=True,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15)
        require(cli.stdout.strip()=='103','Client disagrees with the local node')
        result={'schema':'meglabit-local-tester-result-v1','network':'regtest','height':103,
                'matching_tip':True,'confirmed_payments':2,'encrypted_backup_recovery':True,
                'locked_spend_refused':True,'wrong_passphrase_refused':True,
                'unauthenticated_rpc_refused':True,'wallet_relocked_after_restart':True,
                'command_line_client_verified':True,
                'public_network_tested':False}
        result.update(cookie_checks)
        (work/'RESULT.json').write_text(json.dumps(result,indent=2)+'\n')
        print('PASS local regtest: two confirmed payments, restart and encrypted backup recovery at block 103.')
        print('Test coins have no monetary value. This result does not approve a public release.')
    finally:
        for node in reversed(nodes):
            node.stop()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build',type=Path,required=True)
    parser.add_argument('--work',type=Path,required=True,help='new directory for disposable demo data')
    args=parser.parse_args()
    os.umask(0o077)
    try:
        run(args.build.resolve(),args.work.resolve())
    except (OSError,RuntimeError,ValueError,subprocess.SubprocessError,http.client.HTTPException) as exc:
        parser.exit(1,'Test incomplete: '+str(exc)+'\n')


if __name__=='__main__':
    main()
