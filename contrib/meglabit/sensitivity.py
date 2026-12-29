"""Rehearsal only. Paired exponential block times with an explicit relay delay."""
import json
import random
from statistics import median
from asert import decode, next_bits


def trial(rate, half, delay, seed):
    rng = random.Random(seed)
    initial = 0x1a0266e4
    bits = initial
    elapsed = 0.0
    for h in range(1, 50001):
        mean = 2**256 / ((decode(bits) + 1) * rate * 10**12)
        elapsed += rng.expovariate(1 / mean) + delay
        bits = next_bits(initial, 300, int(elapsed), h-1, half)
        expected = 2**256 / ((decode(bits) + 1) * rate * 10**12)
        if 270 <= expected <= 330:
            return elapsed / 3600
    raise RuntimeError("Trial did not converge")


if __name__ == '__main__':
    results = []
    for delay in (0, 2):
        for rate in (1, 10, 1000):
            for half in (2, 4, 48):
                hours = sorted(trial(rate, half*3600, delay, seed) for seed in range(300))
                results.append(dict(relay_seconds=delay, rate_ths=rate, half_hours=half,
                                    median_hours=round(median(hours), 2),
                                    p95_hours=round(hours[284], 2)))
    print(json.dumps(results, indent=2))
