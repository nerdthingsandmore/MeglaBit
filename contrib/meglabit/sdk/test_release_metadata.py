from copy import deepcopy
import io
import json
from pathlib import Path
import unittest
from unittest.mock import Mock

from release_metadata import ENDPOINT,MAX_BYTES,NoRedirect,USER_AGENT,fetch_release

ROOT=Path(__file__).resolve().parents[3]


class Response(io.BytesIO):
    status=200
    headers={'Content-Type':'application/json'}


class MetadataTest(unittest.TestCase):
    def setUp(self):
        self.data=json.loads((ROOT/'web/public-release.json').read_text())

    def opener(self,data=None):
        return Mock(open=Mock(return_value=Response(json.dumps(self.data if data is None else data).encode())))

    def test_public_snapshot_and_identified_request(self):
        opener=self.opener();actual=fetch_release(opener)
        self.assertEqual(actual,self.data)
        request=opener.open.call_args.args[0]
        self.assertEqual(request.full_url,ENDPOINT)
        self.assertEqual(request.get_method(),'GET')
        self.assertEqual(request.get_header('User-agent'),USER_AGENT)
        self.assertEqual(opener.open.call_args.kwargs,{'timeout':10})
        self.assertNotIn('Authorization',request.headers)

    def test_oversized_body_is_refused(self):
        opener=Mock(open=Mock(return_value=Response(b' '*(MAX_BYTES+1))))
        with self.assertRaises(ValueError):fetch_release(opener)

    def test_unknown_schema_and_ambiguous_flags_are_refused(self):
        variants=[]
        for key,value in (('schema','unknown'),('phase','mainnet')):
            data=deepcopy(self.data);data[key]=value;variants.append(data)
        data=deepcopy(self.data);data['availability']['mainnet']='false';variants.append(data)
        data=deepcopy(self.data);data['source']['commit']='short';variants.append(data)
        for data in variants:
            with self.assertRaises(ValueError):fetch_release(self.opener(data))

    def test_html_and_error_status_are_refused(self):
        for status,kind in ((200,'text/html'),(503,'application/json')):
            response=Response(b'{}');response.status=status;response.headers={'Content-Type':kind}
            with self.assertRaises(ValueError):fetch_release(Mock(open=Mock(return_value=response)))

    def test_redirects_are_not_followed(self):
        self.assertIsNone(NoRedirect().redirect_request(None,None,302,'redirect',{},'https://example.invalid/'))


if __name__=='__main__':
    unittest.main()
