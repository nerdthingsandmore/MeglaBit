"""Release metadata boundary tests; no network or live account operations."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

import portals
from site_assets import UI_CSS,UI_SCRIPT,MAP_SCRIPT

ROOT=Path(__file__).resolve().parent


class PortalTest(unittest.TestCase):
    def setUp(self):
        self.data=json.loads((ROOT/'public-release.json').read_text())

    def load(self,data):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder);(path/'public-release.json').write_text(json.dumps(data))
            with patch('portals.ROOT',path):
                return portals.load_release()

    def test_only_local_preview_is_accepted(self):
        self.assertEqual(self.load(self.data)['phase'],'local-regtest-preview')
        for flag in ('connected_public_testnet','public_mining','mainnet','public_binaries','stable_language_sdk'):
            data=deepcopy(self.data);data['availability'][flag]=True
            with self.assertRaises(ValueError):self.load(data)

    def test_unsafe_artifact_record_is_refused(self):
        for key,value in (('url','https://example.invalid/file.zip'),('name','../file.zip'),
                          ('sha256','0'*63),('bytes',True),('bytes',0),('signed',True)):
            data=deepcopy(self.data);data['artifacts'][0][key]=value
            with self.assertRaises(ValueError):self.load(data)
        data=deepcopy(self.data);data['artifacts'].append(data['artifacts'][0])
        with self.assertRaises(ValueError):self.load(data)

    def test_extra_private_fields_and_account_changes_are_refused(self):
        data=deepcopy(self.data);data['private_note']='not public'
        with self.assertRaises(ValueError):self.load(data)
        data=deepcopy(self.data);data['source']['private_note']='not public'
        with self.assertRaises(ValueError):self.load(data)
        for key,value in (('provider','Other'),('site_stores_passwords',True),
                          ('signup_url','https://example.invalid/signup')):
            data=deepcopy(self.data);data['accounts'][key]=value
            with self.assertRaises(ValueError):self.load(data)

    def test_built_api_matches_reviewed_input(self):
        self.assertEqual(json.loads((ROOT/'release-api.json').read_text()),self.data)
        self.assertLess((ROOT/'release-api.json').stat().st_size,32000)
        self.assertEqual({x['kind'] for x in self.data['artifacts']},
                         {'source','source-history','source-checksums','developer-kit','kit-checksums'})
        self.assertEqual(self.data['source']['commit'],'489f9fc998e69e114bb83e90e684fe4ea5995698')

    def test_fingerprints_match_their_bytes(self):
        for name in (UI_CSS,UI_SCRIPT,MAP_SCRIPT):
            digest=sha256((ROOT/name).read_bytes()).hexdigest()[:12]
            self.assertIn('-'+digest+'.',name)

    def test_real_account_links_and_public_testing_scope(self):
        html=(ROOT/'testing.html').read_text()
        self.assertIn('Sign in on GitHub',html)
        self.assertIn('Create a GitHub account',html)
        self.assertIn('without an account',html)
        self.assertNotRegex(html,r'(?i)<input[^>]+type=[\"\x27]password')
        self.assertIn('href="/developers"',html)
        self.assertIn('meglabit-public-testing-kit-20261230-final.zip',html)
        for name in ('testing','developers'):
            content=(ROOT/(name+'.html')).read_text()
            ids=re.findall(r' id="([^"]+)"',content)
            self.assertEqual(len(ids),len(set(ids)))
            self.assertEqual(len(re.findall('<h1[ >]',content)),1)


if __name__=='__main__':
    unittest.main()
