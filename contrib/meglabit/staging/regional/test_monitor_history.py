import unittest

from monitor_history import FAILED, FINISHED, STARTED, UNIT, validate


def records():
    for index, start in enumerate((100, 160, 220, 280), start=1):
        for step, event in enumerate((STARTED, FINISHED)):
            n = str((start+step)*1_000_000)
            row = dict(UNIT=UNIT, MESSAGE_ID=event, INVOCATION_ID=f"{index:032x}", _BOOT_ID="a"*32,
                       _PID="1", __REALTIME_TIMESTAMP=n, __MONOTONIC_TIMESTAMP=n)
            if step:
                row["JOB_RESULT"] = "done"
            yield row


class TestMonitorHistory(unittest.TestCase):
    def test_valid_fixed_window(self):
        report = validate(records(), 99, 300, 90)
        self.assertTrue(report["passed"])
        self.assertEqual(report["jobs"], 4)
        self.assertEqual(report["max_gap_seconds"], 60)
        self.assertEqual(report["elapsed_seconds"], 180)

    def test_failed_even_after_recovery(self):
        rows = list(records())
        rows[3].update(MESSAGE_ID=FAILED, JOB_RESULT="failed")
        report = validate(rows, 99, 300, 90)
        self.assertFalse(report["passed"])
        self.assertEqual(report["successes"], 3)
        self.assertEqual(len(report["failures"]), 1)

    def test_gap_and_edges(self):
        rows = list(records())
        for trial in (rows[4:], rows[:-4], rows[:2]+rows[4:]):
            report = validate(trial, 99, 300, 90)
            self.assertFalse(report["passed"])
            self.assertGreater(report["max_gap_seconds"], 90)

    def test_torn_or_duplicated_jobs(self):
        rows = list(records())
        for trial in ([], rows[:-1], rows[1:], rows[:1]+rows, rows+rows, rows[:2]+rows[3:]):
            with self.assertRaises(ValueError):
                validate(trial, 99, 300, 90)

    def test_source_identity_and_clock(self):
        for key, value in [("UNIT","other"), ("_PID","2"), ("MESSAGE_ID","other"), ("JOB_RESULT","failed"),
                           ("_BOOT_ID","b"*32), ("INVOCATION_ID","c"*32),
                           ("__MONOTONIC_TIMESTAMP","1"), ("__MONOTONIC_TIMESTAMP","199000000")]:
            rows = list(records())
            rows[3][key] = value
            with self.subTest(field=key), self.assertRaises(ValueError):
                validate(rows, 99, 300, 90)


if __name__ == "__main__":
    unittest.main()
