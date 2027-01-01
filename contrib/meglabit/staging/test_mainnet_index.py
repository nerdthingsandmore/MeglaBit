"""Exercise isolated mainnet index identity with synthetic history."""
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from history import History, MAINNET, Observation, _read_at, address_for
from test_history import Chain, SCRIPT


class MainnetHistory(unittest.TestCase):
    def test_index_and_address_isolation(self):
        with TemporaryDirectory() as d:
            path = Path(d)/'mainnet.sqlite'
            store = History(path,network=MAINNET)
            with closing(store.db):
                node = Chain()
                with self.assertRaisesRegex(ValueError,'wrong source chain'):
                    store.sync(node)
                node.hashes[0] = MAINNET.genesis
                tip = store.sync(node)
            obs = Observation(MAINNET.genesis,5,tip,1200,frozenset())
            mainnet_address = address_for(SCRIPT,MAINNET)
            regtest_address = address_for(SCRIPT)
            def query(route, observation=obs, when=1200, verb='GET'):
                return _read_at(path,observation,route,verb,when,network=MAINNET)
            code, body = query('/v1/addresses/'+mainnet_address)
            self.assertEqual((code,body['balance_atomic'],body['address']),(200,'5',mainnet_address))
            self.assertEqual(query('/v1/addresses/'+regtest_address)[0],400)
            code, tx = query('/v1/transactions/'+f'{101:064x}')
            self.assertEqual((code,tx['outputs']['items'][0]['address']),(200,mainnet_address))
            self.assertEqual(query('/v1/tip',replace(obs,genesis='0'*64))[0],503)
            self.assertEqual(query('/v1/blocks',when=1321)[0],503)
            self.assertEqual(query('/v1/blocks',verb='POST')[0],405)
            self.assertEqual(_read_at(path,obs,'/v1/tip','GET',1200)[0],503)
            original = sha256(path.read_bytes()).digest()
            with self.assertRaisesRegex(ValueError,'dedicated history database'):
                History(path)
            self.assertEqual(original,sha256(path.read_bytes()).digest())

    def test_regtest_index_cannot_be_opened_as_mainnet(self):
        with TemporaryDirectory() as d:
            path=Path(d)/'regtest.sqlite'
            with closing(History(path).db):
                pass
            original=sha256(path.read_bytes()).digest()
            with self.assertRaisesRegex(ValueError,'dedicated history database'):
                History(path,network=MAINNET)
            self.assertEqual(original,sha256(path.read_bytes()).digest())


if __name__=='__main__':
    unittest.main()
