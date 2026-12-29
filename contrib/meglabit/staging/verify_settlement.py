#!/usr/bin/env python3
"""Offline consistency check for private feature_meglabit_settlement reports only."""
import argparse
import json
from pathlib import Path
import re

# Pin the trial independently of the producer. Reject hardware and provider claims.
FIXED = dict(
    genesis='7a6e4d7e0a7c97071c2ca945dc5a9be1e8f476171eabdd819b2af84ba1636c39',
    network='meglabitreg', hardware=False, provider=False, synthetic_terms=True,
    status='confirmed', reward_height=102, height=204, shares=4, candidates=2,
    crash_rollback=True, disagreement_held=True, payment_count=1,
    stages=['prepared', 'pending', 'confirmed', 'pending', 'confirmed', 'confirmed'],
    subsidy=2_500_000_000, fees=1001, minimum=100_000_000, fee_bps=125,
    transfer_cost=1200, spend_fee=1500,
)
IDENTIFIERS = ('orphan', 'block', 'coinbase', 'txid', 'previous_confirmation', 'confirmation', 'spend')


def require(consistent, message):
    if not consistent:
        raise ValueError(message)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), 'duplicate JSON key')
    return result


def read_report(path):
    with path.open('rb') as source:
        content = source.read(4097)
    require(len(content) <= 4096, 'oversize report')
    return json.loads(content.decode('utf-8'), object_pairs_hook=unique)


def verify(reports):
    seen = {FIXED['genesis'], '0' * 64}
    count = 0
    for data in reports:
        require(type(data) is dict and set(data) == set(FIXED) | set(IDENTIFIERS) | {'spent_to', 'outputs'},
                'unexpected report fields')
        for key, expected in FIXED.items():
            require(type(data[key]) is type(expected) and data[key] == expected, 'incorrect '+key)
        for key in IDENTIFIERS:
            value = data[key]
            require(isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value), 'invalid '+key)
            require(value not in seen, 'reused '+key)
            seen.add(value)
        values = data['outputs']
        require(type(values) is list and len(values) == 3 and all(type(x) is int for x in values),
                'expected three integer amounts')
        left, right, retained = values
        gross = data['subsidy'] + data['fees']
        require(sum(values) + data['transfer_cost'] == gross, 'unbalanced payment')
        require(retained == gross * data['fee_bps'] // 10000, 'retained amount')
        require(right >= data['minimum'] and left - right in (0, 1), 'wrong split or threshold')
        require(type(data['spent_to']) is int and data['spent_to'] + data['spend_fee'] == right,
                'recipient spend')
        count += 1
    require(count > 0, 'missing report')
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reports', nargs='+', type=Path)
    args = parser.parse_args()
    try:
        count = verify(read_report(path) for path in args.reports)
    except (OSError, ValueError, RecursionError) as exc:
        parser.exit(1, 'Inconsistent private trial report: '+str(exc)+'\n')
    print(f'PASS private trial count {count}, amounts and recovery states agree')


if __name__ == '__main__':
    main()
