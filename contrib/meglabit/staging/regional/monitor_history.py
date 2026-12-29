"""Measure completed private watch jobs from systemd journal JSON. No network calls."""
import argparse
from datetime import datetime, timezone
import json
import re
import sys


STARTED = "7d4958e842da4a758f6c1cdc7b36dcc5"
FINISHED = "39f53479d3a045ac8e11786248231fbf"
FAILED = "be02cf6855d2428ba40df7e9d022f03d"
UNIT = "megb-watch.service"
SECOND = 1_000_000


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def utc(micros):
    return datetime.fromtimestamp(micros // SECOND, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def validate(rows, begin, end, max_gap):
    """Check a fixed observation interval, including its edges. Do not drop failed jobs."""
    require(0 < begin < end and 0 < max_gap < end - begin, "invalid observation window")
    first, last = begin * SECOND, end * SECOND
    boot = current = previous = None
    ids, times, failures = set(), [], []
    for row in rows:
        event = row.get("MESSAGE_ID")
        if event not in (STARTED, FINISHED, FAILED):
            require("JOB_RESULT" not in row, "unknown job result")
            continue
        require(row["UNIT"] == UNIT and row["_PID"] == "1", "unexpected event source")
        wall = int(row["__REALTIME_TIMESTAMP"])
        if not first <= wall <= last:
            continue
        mono = int(row["__MONOTONIC_TIMESTAMP"])
        run = row["INVOCATION_ID"]
        for key in (run, row["_BOOT_ID"]):
            require(re.fullmatch("[a-f0-9]{32}", key), "invalid journal identifier")
        if boot is None:
            boot = row["_BOOT_ID"]
        require(boot == row["_BOOT_ID"], "multiple boots in one interval")
        if previous:
            real_step, mono_step = wall - previous[0], mono - previous[1]
            require(real_step >= 0 and mono_step >= 0, "reordered journal")
            require(abs(real_step - mono_step) < SECOND, "clock discontinuity")
        previous = wall, mono
        if event == STARTED:
            require(current is None and run not in ids, "overlapping or reused invocation")
            current = run
            ids.add(run)
        else:
            require(current == run, "completion without matching start")
            require(row["JOB_RESULT"] == ("done" if event == FINISHED else "failed"), "inconsistent result")
            current = None
            times.append(wall)
            if event == FAILED:
                failures.append(utc(wall))
    require(current is None and len(times) >= 2, "insufficient or incomplete observations")
    edges = [first, *times, last]
    gaps = [b - a for a, b in zip(edges, edges[1:])]
    missed = sum(gap > max_gap * SECOND for gap in gaps)
    return dict(start_utc=utc(first), end_utc=utc(last), jobs=len(times), successes=len(times)-len(failures),
                first_completion=utc(times[0]), last_completion=utc(times[-1]), failures=failures,
                elapsed_seconds=(times[-1]-times[0]) / SECOND, max_gap_seconds=max(gaps) / SECOND,
                gap_limit_seconds=max_gap, excessive_gaps=missed, passed=not failures and not missed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("begin", type=int, help="UTC start in Unix seconds")
    parser.add_argument("end", type=int, help="UTC end in Unix seconds")
    parser.add_argument("--max-gap", type=int, default=90, help="maximum interval in seconds, including edges")
    args = parser.parse_args()
    try:
        report = validate((json.loads(line) for line in sys.stdin), args.begin, args.end, args.max_gap)
    except (KeyError, AttributeError, ValueError, TypeError, OverflowError, OSError) as error:
        sys.exit(f"Incomplete or invalid watch evidence ({type(error).__name__})")
    print(json.dumps(report, sort_keys=True, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
