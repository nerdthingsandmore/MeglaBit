"""Offline first-block timing model for the historical startup fixture only."""
import argparse
from decimal import Decimal, ROUND_CEILING, localcontext
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from asert import decode, encode


# Bind the model to both jobs issued by the opt-in historical test executable.
PARENT = '00047474bf82579c8d44ba15c5f46da21e7a383b7da1351627047167b6acc1cd'
SPACING = 300
TRIAL_HPS = 100 * 10**12
SPACE = 1 << 256
TRIAL_BITS = 0x1a0266e4
MAX_WINDOW = 31*86400


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def unique(pairs):
    data = dict(pairs)
    require(len(data) == len(pairs), 'duplicate record field')
    return data


def read_startup(path):
    with path.open('rb') as f:
        data = f.read(32769)
    require(0 < len(data) <= 32768, 'need a small startup result')
    lines = data.decode('utf8').splitlines()
    require(sum(line.startswith('{') for line in lines) == 1, 'need exactly one record')
    return json.loads(lines[-1], object_pairs_hook=unique)


def check_jobs(record):
    require(isinstance(record, dict) and record.get('offline') is True and record.get('historical') is True
            and record.get('profile') == 'genesis-only' and record.get('genesis') == PARENT,
            'expected historical genesis-only check')
    jobs = record.get('jobs')
    require(isinstance(jobs, dict) and set(jobs) == set('FBSW') and jobs['S'] is jobs['W'] is None
            and record.get('negative') == 20 and record.get('disconnected_denials') == 8,
            'missing refusal evidence')
    initial = encode(SPACE // (TRIAL_HPS * SPACING) - 1)
    target = decode(initial)
    require(initial == TRIAL_BITS and encode(target) == initial and 0 < target <= decode(0x1d00ffff),
            'wrong illustrative target')
    fields = dict(height=1, previousblockhash=PARENT, bits=f'{initial:08x}', target=f'{target:064x}',
                  coinbasevalue=2500000000, transactions=[], mintime=1797593665, sizelimit=32000000)
    for name, age in [('F',300), ('B',86400)]:
        job = jobs[name]
        fields['curtime'] = fields['mintime']-1+age
        require(isinstance(job, dict) and all(type(job.get(k)) is type(v) and job[k] == v
                                             for k,v in fields.items()), 'wrong initial job')
    return target


def rounded_up(value):
    return int(value.to_integral_value(rounding=ROUND_CEILING))


def estimate(target, seconds, ppm, phases):
    """Piecewise effective hashes/s. Zero-rate spans model an outage or late start."""
    require(type(target) is int and target == decode(TRIAL_BITS), 'historical rehearsal only')
    require(type(seconds) is int and 1 <= seconds <= MAX_WINDOW, 'invalid observation window')
    require(type(ppm) is int and 0 < ppm < 1_000_000, 'probability must be between 0 and 1')
    require(1 <= len(phases) <= 256 and phases[0][0] == 0, 'first segment must start at zero')
    last = -1
    for start, rate in phases:
        require(type(start) is int and last < start < seconds and type(rate) is int and 0 <= rate <= 10**25,
                'invalid or unordered capacity segment')
        last = start
    with localcontext() as ctx:
        ctx.prec = 64
        work = Decimal(SPACE)/(target+1)
        threshold = -(1-Decimal(ppm)/1000000).ln()*work
        attempts = idle = 0
        crossing = None
        for index, (start, rate) in enumerate(phases):
            end = phases[index+1][0] if index+1 < len(phases) else seconds
            if not rate:
                idle += end-start
                continue
            subtotal = (end-start)*rate
            if crossing is None and attempts+subtotal >= threshold:
                crossing = start + rounded_up((threshold-attempts)/rate)
            attempts += subtotal
        probability = 1-(-Decimal(attempts)/work).exp()
        return dict(window_seconds=seconds, confidence_ppm=ppm, effective_phases=phases,
                    zero_rate_seconds=idle, total_hashes=attempts,
                    modeled_probability=format(probability, '.12f'),
                    minimum_steady_hps=rounded_up(threshold/seconds),
                    crossing_second=crossing, within_model_window=crossing is not None)


def parse_phase(item):
    if not re.fullmatch('[0-9]{1,7}:[0-9]{1,26}', item):
        raise argparse.ArgumentTypeError('use START_SECOND:HASHES_PER_SECOND')
    return tuple(map(int, item.split(':')))


def examples():
    # Hypothetical test cases only. The two longer windows expose percentile scaling.
    h = TRIAL_HPS
    return [
        ('steady', 900, 950000, [(0,h)]),
        ('tenth-rate', 900, 950000, [(0,h//10)]),
        ('tenth-rate-long', 9000, 950000, [(0,h//10)]),
        ('late-start', 900, 950000, [(0,0),(60,h)]),
        ('interrupted', 900, 950000, [(0,h),(240,0),(300,h)]),
        ('partial-loss', 900, 950000, [(0,h),(300,h//10)]),
        ('rejoined', 900, 950000, [(0,h),(300,h//10),(600,h)]),
        ('no-work', 900, 950000, [(0,0)]),
        ('higher-confidence', 900, 990000, [(0,h)]),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('startup', type=Path)
    parser.add_argument('--examples', action='store_true')
    parser.add_argument('--window', type=int)
    parser.add_argument('--confidence-ppm', type=int)
    parser.add_argument('--phase', action='append', type=parse_phase)
    args = parser.parse_args()
    custom = [v is not None for v in (args.window,args.confidence_ppm,args.phase)]
    if args.examples and not any(custom):
        cases = examples()
    elif not args.examples and all(custom):
        cases = [('custom', args.window, args.confidence_ppm, args.phase)]
    else:
        parser.error('choose --examples or supply --window, --confidence-ppm and --phase')
    try:
        target = check_jobs(read_startup(args.startup))
        results = {label:estimate(target, seconds, ppm, phases) for label, seconds, ppm, phases in cases}
    except (OSError, ValueError, RecursionError) as exc:
        parser.exit(1, 'Model input rejected: '+str(exc)+'\n')
    print(json.dumps(dict(scope='historical-model-only', hardware=False, approved=False,
                          illustrative_bits=f'{TRIAL_BITS:08x}', target=f'{target:064x}',
                          scenarios=results), indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
