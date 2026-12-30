from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json,unittest
import mainnet_public as m
class MainnetPublicTests(unittest.TestCase):
 def setUp(self):
  self.data={'schema':'meglabit-mainnet-public-v1','phase':'open','checked_utc':'2026-12-30T21:45:01+00:00','source_commit':'a'*40,'commitment_sha256':m.COMMITMENT,'beacon_round':35287912,'beacon_utc':'2026-12-30T21:45:00+00:00','genesis':'1'*64,'proof_sha256':'2'*64,'endpoints':[{'region':r,'host':h,'port':3339} for r,h in [('New Jersey','8.8.8.8'),('Europe','1.1.1.1'),('Singapore','9.9.9.9')]],'physical_mining_verified':False}
 def check(self,d):
  with TemporaryDirectory() as x:
   p=Path(x);(p/'mainnet-public.json').write_text(json.dumps(d))
   with patch.object(m,'ROOT',p):return m.load()
 def test_verified_schema_and_closed_preview_are_separate(self):
  self.assertEqual(self.check(self.data)['phase'],'open')
  d=deepcopy(self.data);d.update(phase='starting',genesis=None,proof_sha256=None,endpoints=[]);self.assertEqual(self.check(d)['phase'],'starting')
 def test_wrong_identity_and_private_fields_are_refused(self):
  for key,value in [('commitment_sha256','0'*64),('beacon_round',1),('source_commit','../x'),('physical_mining_verified',True)]:
   d=deepcopy(self.data);d[key]=value
   with self.assertRaises(ValueError):self.check(d)
  d=deepcopy(self.data);d['password']='do not publish'
  with self.assertRaises(ValueError):self.check(d)
 def test_unverified_start_cannot_publish_connection_fields(self):
  d=deepcopy(self.data);d['phase']='starting'
  with self.assertRaises(ValueError):self.check(d)
 def test_bad_endpoints_are_refused(self):
  for key,value in [('host','127.0.0.1'),('host','<script>'),('port',True),('port',19332),('region','Other')]:
   d=deepcopy(self.data);d['endpoints'][0][key]=value
   with self.assertRaises(ValueError):self.check(d)
 def test_live_guide_uses_solo_address_policy_and_current_source(self):
  from mining_guide import table
  from portals import command
  text=m.live_body('→',self.data,table,command)
  for value in ('0%','YOUR_FULL_MEGLABIT_ADDRESS.nano3s','<code>x</code>','100 blocks'):self.assertIn(value,text)
  self.assertIn(self.data['source_commit'],text);self.assertNotIn('No active service',text)
if __name__=='__main__':unittest.main()
