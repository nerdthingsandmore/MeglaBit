#!/usr/bin/env python3
"""Test the compiled-profile mainnet path with historical inputs in loopback isolation."""
import argparse,base64,http.client,json,os,secrets,socket,stat,subprocess,time
from pathlib import Path
from hashlib import sha256

GENESIS='0003876b1e0c544514aaa0ba7f412a6003f6446240ef4d6e03c556202632acac'
BEACON={'round':34930100,'signature':'a3365b51aa45bef1d2d6a92f4ff06f78a222af01e59c7a02d4c69f953202dd5a38ede65401dbc758b6e71649fd790dbc','randomness':'f327b826b3ccb7cfee7c5d955384d150cd2654e4a7b1237da4faf72a49c79d3a'}
OVERRIDES=('-axionactivationtime','-upgrade9activationheight','-upgrade10activationheight','-upgrade11activationheight','-upgrade12activationheight','-upgrade2027activationtime','-forceblocksize','-mocktime')

def require(ok,reason):
    if not ok:raise RuntimeError(reason)

def wait(check,label,timeout=45):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        try:
            if check():return
        except (OSError,RuntimeError,http.client.HTTPException,json.JSONDecodeError):pass
        time.sleep(.1)
    raise RuntimeError('Timed out: '+label)

def ports(count):
    opened=[]
    try:
        for _ in range(count):
            s=socket.socket();s.bind(('127.0.0.1',0));opened.append(s)
        return [s.getsockname()[1] for s in opened]
    finally:
        for s in opened:s.close()

class Node:
    def __init__(self,build,folder,proof,p2p,rpc,age=300,max_tip_age=None):
        self.age=age;self.max_tip_age=max_tip_age
        self.build=build;self.folder=folder;self.p2p=p2p;self.rpc=rpc;self.proc=None;self.log=None
        folder.mkdir(mode=0o700);(folder/'mainnet.proof').write_bytes(proof);(folder/'meglabit.conf').write_text('# Isolated historical fixture only.\n')
    def start(self):
        cmd=[str(self.build/'src/meglabit-mainnet-fixture'),'-datadir='+str(self.folder),'-server=1','-daemon=0',
             '-port='+str(self.p2p),'-rpcport='+str(self.rpc),'-bind=127.0.0.1','-rpcbind=127.0.0.1','-rpcallowip=127.0.0.1',
             '-connect=0','-dnsseed=0','-discover=0','-listenonion=0','-upnp=0','-natpmp=0','-printtoconsole=0']
        if self.max_tip_age is not None:cmd+=['-maxtipage='+str(self.max_tip_age)]
        env=dict(os.environ,MEGB_TEST_FIXTURE_AGE=str(self.age))
        self.log=(self.folder/'process.log').open('ab');self.proc=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=self.log,stderr=self.log,env=env)
        wait(lambda:self.proc.poll() is None and self.call('getblockchaininfo')['chain']=='main','mainnet fixture startup')
        require(self.call('getblockhash',[0])==GENESIS,'Wrong derived fixture genesis')
        info=self.call('getblockchaininfo');require(info['cashaddr_prefix']=='meglabit' and len(info['chain_commitment_sha256'])==64,'Missing or wrong mainnet profile identity')
        require(stat.S_IMODE((self.folder/'mainnet/.cookie').stat().st_mode)==0o600,'Wrong cookie mode')
    def call(self,method,params=None,error=None,wallet=False):
        cookie=(self.folder/'mainnet/.cookie').read_text().strip();c=http.client.HTTPConnection('127.0.0.1',self.rpc,timeout=10)
        try:
            c.request('POST','/wallet/fixture' if wallet else '/',json.dumps({'id':'fixture','method':method,'params':params or []}),
                      {'Content-Type':'application/json','Authorization':'Basic '+base64.b64encode(cookie.encode()).decode()})
            r=c.getresponse();raw=r.read();data=json.loads(raw)
            if error is not None:
                require(data['error'] and data['error']['code']==error,'Unexpected refusal for '+method);return data['error']
            require(r.status==200 and data['error'] is None,'RPC failed: '+method+' '+str(data.get('error')));return data['result']
        finally:c.close()
    def stop(self):
        if self.proc and self.proc.poll() is None:
            try:self.call('stop')
            except (OSError,RuntimeError,http.client.HTTPException,json.JSONDecodeError):self.proc.terminate()
            try:self.proc.wait(timeout=30)
            except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait(timeout=10);raise
        if self.log:self.log.close();self.log=None

def run(build,work):
    require(os.geteuid()!=0 and [n for _,n in socket.if_nameindex()]==['lo'],'Use an ordinary user in a loopback-only network namespace')
    require(not work.exists() and not work.is_symlink(),'Use a new fixture directory')
    os.umask(0o077);work.mkdir(mode=0o700);build=build.resolve();work=work.resolve()
    exe=build/'src/meglabit-mainnet-fixture';tool=build/'src/meglabit-proof-fixture';client=build/'src/meglabit-mainnet-client-fixture'
    require(all(p.is_file() for p in (exe,tool,client)),'Build the explicit fixture targets first')
    beacon=work/'historical-beacon.json';beacon.write_text(json.dumps(BEACON)+'\n');proof_file=work/'canonical.proof'
    result=subprocess.run([str(tool),str(beacon),str(proof_file)],capture_output=True,text=True,timeout=20)
    require(result.returncode==0 and GENESIS in result.stdout,'Proof utility could not verify historical fixture')
    proof=proof_file.read_bytes();require(len(proof)==128 and stat.S_IMODE(proof_file.stat().st_mode)==0o600,'Wrong proof record/mode')
    preserved=sha256(proof).hexdigest();again=subprocess.run([str(tool),str(beacon),str(proof_file)],capture_output=True,text=True,timeout=20)
    require(again.returncode!=0 and sha256(proof_file.read_bytes()).hexdigest()==preserved,'Existing proof was overwritten')
    bad_records=[dict(BEACON,round=BEACON['round']+1),dict(BEACON,randomness='00'*32),dict(BEACON,signature='00'*48),dict(BEACON,extra=1)]
    signature=bytes.fromhex(BEACON['signature']);flipped=bytes([signature[0]^32])+signature[1:]
    bad_records.append(dict(BEACON,signature=flipped.hex(),randomness=sha256(flipped).hexdigest()))
    for i,record in enumerate(bad_records):
        path=work/f'bad-beacon-{i}.json';path.write_text(json.dumps(record));out=work/f'bad-proof-{i}'
        r=subprocess.run([str(tool),str(path),str(out)],capture_output=True,timeout=15)
        require(r.returncode!=0 and not out.exists(),'Unverified beacon produced an output')
    duplicate=work/'duplicate.json';duplicate.write_text('{"round":34930100,"signature":"x","signature":"y"}')
    require(subprocess.run([str(tool),str(duplicate),str(work/'duplicate-proof')],capture_output=True,timeout=15).returncode!=0 and not (work/'duplicate-proof').exists(),'Duplicate beacon keys accepted')
    negative=0
    def refusal(label,raw=proof,extra=(),config=None,kind=None):
        nonlocal negative
        folder=work/label;folder.mkdir(mode=0o700);path=folder/'mainnet.proof'
        if kind=='link':path.symlink_to(proof_file)
        elif kind=='fifo':os.mkfifo(path,0o600)
        elif kind=='directory':path.mkdir()
        elif raw is not None:path.write_bytes(raw)
        (folder/'meglabit.conf').write_text(config or '# Empty test configuration\n')
        r=subprocess.run([str(exe),'-datadir='+str(folder),'-listen=0','-connect=0','-dnsseed=0','-server=0',*extra],capture_output=True,text=True,timeout=15)
        require(r.returncode==1,'Invalid startup was not cleanly refused: '+label)
        require(not (folder/'mainnet').exists() and not list(folder.rglob('.cookie')) and not list(folder.rglob('wallet.dat')),'Startup created chain/wallet state before verification: '+label)
        negative+=1
    refusal('missing',raw=None);refusal('short',raw=proof[:-1]);refusal('trailing',raw=proof+b'\0')
    refusal('symlink',kind='link');refusal('pipe',kind='fifo');refusal('directory',kind='directory')
    for label,index in (('domain',0),('commitment',8),('round',40),('randomness',96)):
        raw=bytearray(proof);raw[index]^=1;refusal(label,raw=raw)
    raw=bytearray(proof);raw[48]^=32;raw[96:128]=sha256(raw[48:96]).digest();refusal('signature',raw=raw)
    for i,arg in enumerate(OVERRIDES):
        refusal(f'cli-override-{i}',extra=(arg+'=0',))
        refusal(f'config-override-{i}',config='[main]\n'+arg[1:]+'=0\n')
    # The real production profile must refuse the historical fixture proof.
    ordinary=work/'ordinary';ordinary.mkdir(mode=0o700);(ordinary/'mainnet.proof').write_bytes(proof)
    r=subprocess.run([str(build/'src/meglabitd'),'-datadir='+str(ordinary),'-listen=0','-connect=0'],capture_output=True,text=True,timeout=15)
    require(r.returncode==1 and 'Wrong mainnet proof domain, commitment or round' in r.stderr and not (ordinary/'mainnet').exists(),'A fixture enabled the ordinary release')
    public_tool=work/'ordinary-tool-proof';r=subprocess.run([str(build/'src/meglabit-proof'),str(beacon),str(public_tool)],capture_output=True,text=True,timeout=15)
    require(r.returncode==1 and not public_tool.exists(),'Normal proof utility used unaccepted fixture inputs')
    p=ports(4);nodes=[Node(build,work/'node-a',proof,p[0],p[1]),Node(build,work/'node-b',proof,p[2],p[3])]
    try:
        a,b=nodes;a.start();require(not a.call('getblockchaininfo')['initialblockdownload'],'Fresh verified genesis cannot leave IBD')
        a.call('getblocktemplate',error=-9)
        b.start();a.call('addnode',['127.0.0.1:'+str(b.p2p),'onetry'])
        wait(lambda:a.call('getconnectioncount')>=1 and b.call('getconnectioncount')>=1,'P2P handshake')
        a.call('ping')
        wait(lambda:any(x.get('pingtime',0)>0 for x in a.call('getpeerinfo')),'completed peer handshake')
        job=a.call('getblocktemplate')
        require(job['height']==1 and job['previousblockhash']==GENESIS and job['bits']=='1d00ffff' and job['coinbasevalue']==2500000000,'Wrong first rewarded job')
        require(a.call('getblockcount')==b.call('getblockcount')==0 and a.call('getbestblockhash')==b.call('getbestblockhash')==GENESIS,'Peers disagreed about canonical genesis')
        a.call('createwallet',['fixture']);address=a.call('getnewaddress',wallet=True);require(address.startswith('meglabit:'),'Wrong mainnet CashAddr')
        a.call('encryptwallet',[secrets.token_urlsafe(24)],wallet=True);a.call('backupwallet',[str(work/'fixture-encrypted-wallet.dat')],wallet=True)
        c=http.client.HTTPConnection('127.0.0.1',a.rpc,timeout=10)
        c.request('POST','/',json.dumps({'id':1,'method':'getblockcount','params':[]}));response=c.getresponse();response.read();require(response.status==401,'Unauthenticated RPC accepted');c.close()
        cli=subprocess.run([str(client),'-datadir='+str(a.folder),'-rpcport='+str(a.rpc),'getblockcount'],capture_output=True,text=True,timeout=15)
        require(cli.returncode==0 and cli.stdout.strip()=='0','Mainnet CLI cookie/datadir mismatch')
        a.stop();a.start();require(a.call('getblockhash',[0])==GENESIS and a.call('getblockcount')==0,'Restart changed genesis')
        a.stop();(a.folder/'mainnet.proof').unlink()
        r=subprocess.run([str(exe),'-datadir='+str(a.folder),'-listen=0','-connect=0','-server=0'],capture_output=True,text=True,timeout=15)
        require(r.returncode==1 and not list(a.folder.rglob('.cookie')),'Existing chain bypassed missing proof on restart')
        b.stop()
        # Ordinary stale-tip protection remains active; an explicit bounded
        # bootstrap policy permits the expected one-day hardware delay.
        for label,age,limit,allowed in (('default-stale',86400+300,None,False),
                                      ('delayed-bootstrap',86400+300,172800,True),
                                      ('expired-bootstrap',172800+1,172800,False)):
            q=ports(4)
            pair=[Node(build,work/(label+'-'+str(i)),proof,q[2*i],q[2*i+1],age,limit) for i in range(2)]
            nodes.extend(pair);left,right=pair;left.start();right.start()
            require(left.call('getblockchaininfo')['initialblockdownload']==(not allowed),'Wrong bootstrap-age download state')
            left.call('addnode',['127.0.0.1:'+str(right.p2p),'onetry']);left.call('ping')
            wait(lambda:any(x.get('pingtime',0)>0 for x in left.call('getpeerinfo')),'delayed peer handshake')
            if allowed:
                delayed=left.call('getblocktemplate');require(delayed['height']==1 and delayed['bits']=='1d00ffff','Delayed first job unavailable')
            else:left.call('getblocktemplate',error=-10)
            left.stop();right.stop()
        result={'schema':'meglabit-mainnet-startup-fixture-v1','scope':'historical isolated fixture only','native_network_id':'main','proof_verified_before_startup':True,'prestartup_negative_cases':negative,
                'proof_utility_invalid_cases':len(bad_records)+1,'genesis':GENESIS,'matching_peers':2,'height':0,'first_reward_bits':'1d00ffff','first_reward_atomic':2500000000,
                'first_template_verified':True,'one_day_delayed_first_job_verified':True,'default_stale_tip_refused':True,'expired_bootstrap_grace_refused':True,'disconnected_template_refused':True,'mainnet_cashaddr_verified':True,'encrypted_backup_created':True,'mainnet_cli_verified':True,
                'proof_required_again_after_restart':True,'normal_release_rejects_historical_fixture':True,'real_mainnet_tested':False,'hardware_work_tested':False,'public_mining_started':False}
        (work/'RESULT.json').write_text(json.dumps(result,indent=2)+'\n');print('PASS isolated compiled-profile startup, first job, peer agreement, wallet/CLI and proof/override refusals.')
    finally:
        for node in reversed(nodes):node.stop()

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--build',type=Path,required=True);p.add_argument('--work',type=Path,required=True);a=p.parse_args()
    run(a.build,a.work)
