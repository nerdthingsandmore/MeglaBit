"""Generate differential inputs from BCHN run01..run12 and MEGB rehearsal cases."""
import random
import sys
from pathlib import Path


def decode(bits):
    return ((bits & 0x7fffff) << (8 * (bits >> 24))) >> 24


def encode(target):
    size = (target.bit_length() + 8) // 8
    return (size << 24) | ((target << 24) >> (8 * size))


def next_bits(bits, spacing, elapsed, height_delta, half):
    drift = elapsed - spacing * (height_delta + 1)
    magnitude = abs(drift) * 65536 // half
    shift, f = divmod(-magnitude if drift < 0 else magnitude, 65536)
    fraction = f * (195766423245049 + f * (971821376 + 5127 * f))
    factor = 65536 + ((fraction + 2**47) // 2**48)
    limit = decode(0x1d00ffff)
    if shift > 256:
        return encode(limit)
    target = (decode(bits) * factor << max(0, shift)) >> (16 + max(0, -shift))
    return encode(min(limit, max(1, target)))


def vectors(directory):
    for i in range(1, 13):
        lines = (directory / f'run{i:02}').read_text().splitlines()
        anchor, parent, bits = [int(s.split()[-1], 0) for s in lines[1:4]]
        for line in lines[8:]:
            if not line.strip() or line.startswith('#'):
                continue
            _, h, t, expected = [int(v, 0) for v in line.split()]
            args = bits, 600, t - parent, h - anchor, 172800
            if next_bits(*args) != expected:
                raise ValueError((i, line))
            yield (*args, expected)
    rng = random.Random(20261218)
    for half in (7200, 14400, 172800):
        for h in (1, 2, 100, 420000, 1000000):
            for drift in [-300*half, -half, -1, 0, 1, half, 300*half] + [
                    rng.randint(-8*half, 8*half) for _ in range(1000)]:
                args = 0x1a0266e4, 300, h*300 + drift, h-1, half
                yield (*args, next_bits(*args))


if __name__ == '__main__':
    rows = list(vectors(Path(sys.argv[1])))
    print(len(rows))
    for row in rows:
        print(*row)
