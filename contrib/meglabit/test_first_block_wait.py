"""Independent checks for the private first-block model. No network or mining."""
from copy import deepcopy
import math
from pathlib import Path
import random
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from first_block_wait import check_jobs, estimate, examples, read_startup, parse_phase


H = 100_000_000_000_000
TARGET = 0x266e4 << 184
WORK = 2**256/(TARGET+1)


class TimingTests(unittest.TestCase):
    def test_interrupted(self):
        scenarios = {key:estimate(TARGET, win, ppm, phases) for key,win,ppm,phases in examples()}
        self.assertEqual(len(scenarios), 9)
        self.assertEqual(scenarios['steady']['crossing_second'], 899)
        self.assertEqual(scenarios['tenth-rate-long']['crossing_second'], 8988)
        self.assertIsNone(scenarios['tenth-rate']['crossing_second'])
        self.assertIsNone(scenarios['higher-confidence']['crossing_second'])
        self.assertEqual(scenarios['no-work']['zero_rate_seconds'], 900)
        self.assertEqual(float(scenarios['no-work']['modeled_probability']), 0)
        for key in ('total_hashes', 'zero_rate_seconds', 'modeled_probability', 'within_model_window'):
            self.assertEqual(scenarios['late-start'][key], scenarios['interrupted'][key])
        self.assertFalse(scenarios['interrupted']['within_model_window'])
        self.assertLess(scenarios['partial-loss']['total_hashes'], scenarios['rejoined']['total_hashes'])

    def test_boundary(self):
        limit = estimate(TARGET, 900, 950000, [(0,H)])['minimum_steady_hps']
        self.assertEqual(limit, 99857879536802)
        # Both display probabilities round to 0.95. Compare unrounded work.
        self.assertFalse(estimate(TARGET, 900, 950000, [(0,limit-1)])['within_model_window'])
        self.assertEqual(estimate(TARGET, 900, 950000, [(0,limit)])['crossing_second'], 900)
        self.assertIsNone(estimate(TARGET, 900, 950000, [(0,0),(2,H)])['crossing_second'])
        self.assertEqual(estimate(TARGET, 900, 950000, [(0,0),(1,H)])['crossing_second'], 900)
        self.assertEqual(estimate(TARGET, 1000, 950000, [(0,H),(899,0)])['crossing_second'], 899)

    def test_against_per_second_reference(self):
        rng = random.Random(1776)
        for _ in range(256):
            window = rng.randrange(20, 1800)
            confidence = rng.choice((500000, 950000, 990000, 999999))
            marks = [0]+sorted(rng.sample(range(1,window), 6))
            phases = [(i,rng.choice((0,H//10,H,3*H,10*H))) for i in marks]
            change = dict(phases)
            work = 0
            crossed = None
            for sec in range(window):
                if sec in change:
                    rate = change[sec]
                work += rate
                if crossed is None and -math.expm1(-work/WORK) >= confidence/1e6:
                    crossed = sec+1
            row = estimate(TARGET, window, confidence, phases)
            self.assertEqual(row['total_hashes'], work)
            self.assertEqual(row['crossing_second'], crossed)
            self.assertEqual(row['within_model_window'], crossed is not None)
            self.assertAlmostEqual(float(row['modeled_probability']), -math.expm1(-work/WORK), delta=6e-13)

    def test_invalid_inputs(self):
        self.assertEqual(parse_phase('0:100000000000000'), (0,H))
        for bad in ([], [(3,H)], [(0,-1)], [(0,True)], [(0,10**26)], [(0,H),(900,H)],
                    [(0,H),(0,0)], [(0,H),(3,H),(2,0)], [(i,H) for i in range(257)]):
            with self.assertRaises(ValueError):
                estimate(TARGET, 900, 950000, bad)
        for t,w,p in [(TARGET-1,900,950000),(TARGET,0,950000),(TARGET,900,0),
                      (TARGET,900,1000000),(TARGET,900,0.95),(TARGET,True,950000)]:
            with self.assertRaises(ValueError):
                estimate(t,w,p,[(0,H)])

    def test_job_changes(self):
        parent = '00047474bf82579c8d44ba15c5f46da21e7a383b7da1351627047167b6acc1cd'
        job = dict(height=1, previousblockhash=parent, bits='1a0266e4', target=f'{TARGET:064x}',
                   coinbasevalue=2500000000, transactions=[], mintime=1797593665, sizelimit=32000000)
        record = dict(offline=True, historical=True, profile='genesis-only', genesis=parent,
                      negative=20, disconnected_denials=8, jobs=dict(S=None,W=None,
                      F=dict(job, curtime=1797593964), B=dict(job, curtime=1797680064)))
        self.assertEqual(check_jobs(record), TARGET)
        for key,value in [('historical',False),('offline',1),('genesis','0'*64),
                          ('disconnected_denials',0),('negative',19)]:
            with self.assertRaises(ValueError):
                check_jobs(dict(record, **{key:value}))
        for case in ('F','B'):
            for key,value in [('height',True),('bits','207fffff'),('target','f'*64),('coinbasevalue',0),
                              ('curtime',1797593664),('transactions',[{}]),('previousblockhash','0'*64)]:
                data=deepcopy(record)
                data['jobs'][case][key]=value
                with self.assertRaises(ValueError):
                    check_jobs(data)
        for denied in ('S','W'):
            data=deepcopy(record)
            data['jobs'][denied]=job
            with self.assertRaises(ValueError):
                check_jobs(data)

    def test_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'input'
            for text in ('', '{}\n{}', '{"a":1,"a":2}', 'x'*32769, '{incomplete'):
                path.write_text(text)
                with self.assertRaises(ValueError):
                    read_startup(path)


if __name__ == '__main__':
    unittest.main()
