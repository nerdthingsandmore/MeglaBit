"""Synthetic cases for the read-only private regtest comparison."""
import unittest

from agreement import GENESIS, MAX_HEIGHT, REGIONS, capture, compare


def fixture(*path, **changes):
    result = dict(observed=1000, header_time=100, chain=[GENESIS, *path],
                  work=f'{2*(len(path)+1):064x}', headers=len(path), utxo='4'*64,
                  outputs=5, finalized=None, parked=0, parked_ahead=0)
    result.update(changes)
    return result


X, Y, Z = (n*64 for n in '123')


class AgreementTest(unittest.TestCase):
    def compare_three(self, last, *issues, first=None):
        first = first or fixture(X, Y)
        result = compare(dict(zip(REGIONS, [first, first, last])), 1000)
        self.assertEqual(result['issues'], sorted(issues))
        self.assertEqual(result['agreed'], not issues)
        self.assertEqual(result['complete'], 'unavailable' not in issues)
        return result

    def test_agree_different_local_marker_and_old_fork(self):
        report = self.compare_three(fixture(X, Y, finalized=1, parked=1))
        self.assertEqual(report['common_height'], 2)
        self.assertNotIn('chain', report['nodes']['nj'])

    def test_age_bounds(self):
        for t in (880, 1005):
            self.compare_three(fixture(X, Y, observed=t))
        for t in (879, 1006):
            self.compare_three(fixture(X, Y, observed=t), 'unavailable')

    def test_missing_and_malformed(self):
        for s in [None, {}, fixture(X, Y, chain=[Z]), fixture(X, X), fixture(X, 'junk'),
                  fixture(X, Y, work='1'), fixture(X, Y, finalized=False), fixture(X, Y, finalized=3),
                  fixture(X, Y, outputs=-1), fixture(X, Y, parked_ahead=1),
                  fixture(X, Y, chain=[GENESIS]*(MAX_HEIGHT+2)), fixture(X, Y, headers=1)]:
            report = self.compare_three(s, 'unavailable')
            self.assertIsNone(report['nodes']['sg'])

    def test_wrong_slots(self):
        with self.assertRaises(ValueError):
            compare({'eu': fixture()}, 1000)

    def test_work(self):
        self.compare_three(fixture(X, Y, work='0'*64), 'unexpected-work')

    def test_unspent_set(self):
        self.compare_three(fixture(X, Y, utxo=Z), 'utxo-disagreement')
        self.compare_three(fixture(X, Y, outputs=4), 'utxo-disagreement')

    def test_lag(self):
        report = self.compare_three(fixture(X), 'behind', first=fixture(X, Y, finalized=2))
        self.assertEqual(report['common_height'], 1)

    def test_finalized_conflict(self):
        self.compare_three(fixture(X, Z, finalized=2), 'equal-work-fork', 'finalized-conflict')
        self.compare_three(fixture(X, Z, finalized=1), 'equal-work-fork')
        self.compare_three(fixture(X, Z, Y), 'unequal-work-fork', 'finalized-conflict',
                           first=fixture(X, Y, finalized=2))

    def test_headers_and_parked(self):
        report = self.compare_three(fixture(X, Y, headers=3, parked=1, parked_ahead=1),
                                    'headers-ahead', 'parked-branch')
        self.assertTrue(report['complete'])

    def test_capture_tip_race(self):
        info = dict(chain='regtest', blocks=0, headers=0, bestblockhash=GENESIS, chainwork=f'{2:064x}')
        calls = dict(getblockchaininfo=[info, dict(info, bestblockhash=X)],
                     getblockhash=[GENESIS], getblockheader=[dict(height=0, hash=GENESIS,
                     time=100, chainwork=info['chainwork'])], gettxoutsetinfo=[dict(height=0, bestblock=GENESIS,
                     hash_serialized_3=X, txouts=0)], getfinalizedblockhash=['', ''],
                     getchaintips=[[dict(hash=GENESIS, height=0, status='active')]])
        with self.assertRaises(ValueError):
            capture(lambda method, *args: calls[method].pop(0))
        self.assertEqual(calls['getblockchaininfo'], [])


if __name__ == '__main__':
    unittest.main()
