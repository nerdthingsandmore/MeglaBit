"""Validate a public gateway against historical, loopback-only mainnet fixtures.

This creates disposable wallets and proposal templates, never real mainnet work.
Run as an ordinary user inside a network namespace with only loopback present.
"""
from pathlib import Path
from hashlib import sha256
import argparse,base64,hmac,http.client,importlib.util,io,json,os,secrets,signal,socket,subprocess,sys,time
R=Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location('mainnet_fixture',R/'contrib/meglabit/public-testing/mainnet_startup.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
sys.path.insert(0,str(R/'test/functional'))
from test_framework.messages import CBlock,CTransaction

class Stratum:
 def __init__(self,port):
  self.sock=socket.create_connection(('127.0.0.1',port),timeout=5);self.buf=b'';self.messages=[]
 def send(self,ident,method,params):self.sock.sendall(json.dumps({'id':ident,'method':method,'params':params}).encode()+b'\n')
 def read(self,timeout=8):
  deadline=time.monotonic()+timeout
  while b'\n' not in self.buf:
   self.sock.settimeout(max(.01,deadline-time.monotonic()));part=self.sock.recv(16384)
   if not part:raise RuntimeError('Stratum closed before result')
   self.buf+=part;m.require(len(self.buf)<=65536,'Unbounded Stratum response')
  line,self.buf=self.buf.split(b'\n',1);value=json.loads(line);self.messages.append(value);return value
 def response(self,ident,timeout=10):
  deadline=time.monotonic()+timeout
  while True:
   value=self.read(max(.01,deadline-time.monotonic()))
   if value.get('id')==ident:return value
 def subscribe(self):
  self.send(1,'mining.subscribe',['MeglaBit public protocol QA/1'])
  response=self.response(1);m.require(response.get('error') is None and len(response['result'])==3,'Subscription failed')
  m.require(not any(x.get('method')=='mining.notify' for x in self.messages),'Payout job leaked before authorization')
  self.extra1=bytes.fromhex(response['result'][1]);self.extra2=response['result'][2]
 def authorize(self,name,allowed):
  self.send(2,'mining.authorize',[name,'x']);response=self.response(2)
  m.require(bool(response.get('result'))==allowed,'Wrong authorization result')
  if not allowed:
   m.require(not any(x.get('method')=='mining.notify' for x in self.messages),'Invalid worker received a mining job')
   return
  deadline=time.monotonic()+10
  while True:
   value=self.read(max(.01,deadline-time.monotonic()))
   if value.get('method')=='mining.notify':return value['params']
 def close(self):self.sock.close()

def run(work,build,gateway):
 B=build.resolve();gateway=gateway.resolve()
 m.require(gateway.is_file() and os.access(gateway,os.X_OK),'Executable gateway required')
 m.require(os.geteuid()!=0 and [n for _,n in socket.if_nameindex()]==['lo'],'Private ordinary-user loopback test only')
 m.require(not work.exists(),'Use a new test directory');os.umask(0o077);work.mkdir(mode=0o700)
 beacon=work/'beacon.json';beacon.write_text(json.dumps(m.BEACON));proof=work/'mainnet.proof'
 r=subprocess.run([str(B/'src/meglabit-proof-fixture'),str(beacon),str(proof)],capture_output=True,text=True,timeout=20);m.require(r.returncode==0,'Fixture proof preparation failed')
 raw=proof.read_bytes();q=m.ports(4);nodes=[m.Node(B,work/('node-'+str(i)),raw,q[2*i],q[2*i+1],age='system',max_tip_age=2147483647) for i in range(2)]
 pool=None;pool_log=None;clients=[]
 try:
  a,b=nodes
  user='megbpool';password=secrets.token_urlsafe(24);salt=secrets.token_hex(16)
  digest=hmac.new(salt.encode(),password.encode(),'sha256').hexdigest()
  methods='getblockchaininfo,getblockhash,getblocktemplate,getblockcount,getbestblockhash,getblockheader,getrawtransaction,decoderawtransaction,submitblock'
  (a.folder/'meglabit.conf').write_text('[main]\nrpcauth='+user+':'+salt+'$'+digest+'\nrpcwhitelistdefault=0\nrpcwhitelist='+user+':'+methods+'\n')
  a.start();b.start();a.call('addnode',['127.0.0.1:'+str(b.p2p),'onetry']);a.call('ping')
  m.wait(lambda:any(x.get('pingtime',0)>0 for x in a.call('getpeerinfo')),'fixture peer agreement')
  info=a.call('getblockchaininfo');m.require(not info['initialblockdownload'],'Fixture IBD did not clear')
  a.call('createwallet',['fixture']);addresses=[a.call('getnewaddress',wallet=True) for _ in range(3)]
  scripts={addr:bytes.fromhex(a.call('validateaddress',[addr])['scriptPubKey']) for addr in addresses}
  def limited_rpc(method,credential):
   con=http.client.HTTPConnection('127.0.0.1',a.rpc,timeout=5)
   try:
    con.request('POST','/',json.dumps({'id':'limited','method':method,'params':[]}),{'Content-Type':'application/json','Authorization':'Basic '+base64.b64encode(credential.encode()).decode()})
    response=con.getresponse();response.read();return response.status
   finally:con.close()
  m.require(limited_rpc('getblockchaininfo',user+':'+password)==200,'Restricted mining identity cannot read chain')
  m.require(limited_rpc('getwalletinfo',user+':'+password)==403,'Mining credentials granted wallet RPC')
  m.require(limited_rpc('getblockchaininfo',user+':wrong-'+password)==401,'Invalid mining password was accepted')
  port=m.ports(1)[0];logdir=work/'pool-logs';logdir.mkdir(mode=0o700)
  cfg={'btcd':[{'url':'127.0.0.1:'+str(a.rpc),'auth':user,'pass':password,'notify':False}],
       'bchaddress':addresses[0],'poolfee':0,'btcsig':'MEGB public QA','serverurl':['127.0.0.1:'+str(port)],
       'blockpoll':250,'nonce1length':4,'nonce2length':4,'mindiff':1,'startdiff':1,'maxdiff':1,'maxclients':24,'version_mask':'1fffe000','logdir':str(logdir)}
  path=work/'pool.json';path.write_text(json.dumps(cfg));path.chmod(0o600)
  env=dict(os.environ,MEGB_MAINNET_GENESIS=m.GENESIS,MEGB_MAINNET_COMMITMENT=info['chain_commitment_sha256']);env.pop('MEGB_PRIVATE_WORKER',None);env.pop('MEGB_PRIVATE_PASSWORD',None)
  pool_log=(work/'pool.log').open('ab');pool=subprocess.Popen([str(gateway),'-B','-l','5','-n','megb-public-qa','-c',str(path),'-s','/tmp/megb-public-'+os.urandom(3).hex()],env=env,stdout=pool_log,stderr=pool_log,stdin=subprocess.DEVNULL)
  def listening():
   if pool.poll() is not None:raise ValueError('Public gateway exited; inspect private pool log')
   try:s=socket.create_connection(('127.0.0.1',port),timeout=.5);s.close();return True
   except OSError:return False
  m.wait(listening,'public-mode Stratum listener',60)
  payouts=[]
  for i,address in enumerate(addresses[1:]):
   c=Stratum(port);clients.append(c);c.subscribe();job=c.authorize(address+'.nano-'+str(i),True)
   cb=bytes.fromhex(job[2])+c.extra1+bytes(c.extra2)+bytes.fromhex(job[3]);tx=CTransaction();tx.deserialize(io.BytesIO(cb));tx.rehash()
   m.require(len(tx.vout)==1 and tx.vout[0].nValue==2500000000 and tx.vout[0].scriptPubKey==scripts[address],'Solo job paid a different address or fee')
   m.require(tx.vout[0].scriptPubKey!=scripts[addresses[0]],'Miner job used the bootstrap/pool address')
   m.require(job[4]==[] and job[6]=='1d00ffff','Wrong first-job branch or work target')
   notified=bytes.fromhex(job[1]);wire=b''.join(notified[n:n+4][::-1] for n in range(0,32,4));previous=int.from_bytes(wire,'little')
   m.require(f'{previous:064x}'==m.GENESIS,'Wrong Stratum previous-hash encoding')
   block=CBlock();block.nVersion=int(job[5],16);block.hashPrevBlock=previous;block.nTime=int(job[7],16);block.nBits=int(job[6],16);block.nNonce=0;block.vtx=[tx];block.hashMerkleRoot=block.calc_merkle_root()
   proposal=a.call('getblocktemplate',[{'mode':'proposal','data':block.serialize().hex()}])
   m.require(proposal is None,'Node refused the public gateway height-one proposal: '+str(proposal));payouts.append(True)
  for worker in ('rig01',addresses[1][9:],addresses[1]+'.rig/../../escape',addresses[1]+'.',addresses[1][:-1]+('q' if addresses[1][-1]!='q' else 'p')+'.bad'):
   c=Stratum(port);clients.append(c);c.subscribe();c.authorize(worker,False)
  # Verify refusal using the real node, changing only the expected identity.
  for c in clients:c.close()
  clients.clear();pool.terminate();pool.wait(timeout=15);pool_log.close();pool=None
  for field in ('GENESIS','COMMITMENT'):
   env_bad=dict(env);key='MEGB_MAINNET_'+field
   env_bad[key]=('0' if env_bad[key][0]!='0' else '1')+env_bad[key][1:]
   reject_log=work/('wrong-'+field.lower()+'.log');pool_log=reject_log.open('ab')
   pool=subprocess.Popen([str(gateway),'-B','-l','5','-n','megb-public-qa','-c',str(path),'-s','/tmp/megb-negative-'+os.urandom(3).hex()],env=env_bad,stdout=pool_log,stderr=pool_log,stdin=subprocess.DEVNULL)
   m.wait(lambda:'Refusing backend with wrong MEGB mainnet identity' in reject_log.read_text(),'foreign backend refusal',15)
   time.sleep(.2)
   m.require('generator ready' not in reject_log.read_text(),'Wrong backend became ready')
   pool.terminate();pool.wait(timeout=15);pool_log.close();pool=None
  # Reject non-solo and non-zero-fee configurations before accepting clients.
  for mode in ('pooled','fee'):
   bad_cfg=dict(cfg)
   if mode=='fee':bad_cfg['poolfee']=1
   bad_path=work/('wrong-'+mode+'.json');bad_path.write_text(json.dumps(bad_cfg));bad_path.chmod(0o600)
   cmd=[str(gateway),'-l','5','-n','megb-public-qa','-c',str(bad_path),'-s','/tmp/megb-mode-'+os.urandom(3).hex()]
   if mode=='fee':cmd.insert(1,'-B')
   out=subprocess.run(cmd,env=env,capture_output=True,text=True,timeout=10)
   m.require(out.returncode!=0 and 'requires solo mode, zero fee' in out.stdout+out.stderr,'Unsafe pool mode accepted')
  m.require(a.call('getblockcount')==b.call('getblockcount')==0,'A proposal was incorrectly credited as mined work')
  result={'schema':'meglabit-public-gateway-interop-v1','scope':'isolated historical compiled-profile fixture only','mainnet_prefix':'meglabit','backend_commitment_and_genesis_verified':True,'wrong_backend_identities_refused':2,'unsafe_pool_modes_refused':2,'restricted_mining_rpc_verified':True,'wallet_rpc_denied':True,'wrong_rpc_password_denied':True,'distinct_miner_payouts':len(payouts),'height_one_proposals_accepted':len(payouts),'pool_fee_percent':0,'unauthorized_payout_fallback':False,'invalid_workers_refused':5,'ordinary_password_x_accepted':True,'stratum_previous_hash_verified':True,'rewarded_blocks_created':0,'asic_or_real_mainnet_tested':False,'public_listener_opened':False}
  (work/'RESULT.json').write_text(json.dumps(result,indent=2)+'\n');print('PASS public-mode mainnet gateway: distinct miner payouts, valid first-block proposals and strict worker refusal.')
 finally:
  for c in clients:
   try:c.close()
   except OSError:pass
  if pool and pool.poll() is None:
   pool.terminate()
   try:pool.wait(timeout=15)
   except subprocess.TimeoutExpired:pool.kill();pool.wait(timeout=10)
  if pool_log:pool_log.close()
  for node in reversed(nodes):node.stop()

if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--work',type=Path,required=True);p.add_argument('--build',type=Path,required=True);p.add_argument('--gateway',type=Path,required=True);a=p.parse_args();run(a.work,a.build,a.gateway)
