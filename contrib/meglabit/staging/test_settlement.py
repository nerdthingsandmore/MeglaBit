"""Exercise the offline checker against a real private trial report and altered copies."""
import json
from pathlib import Path
import sys
import tempfile

from verify_settlement import IDENTIFIERS, read_report, verify


def rejected(reports, reason):
    try:
        verify(reports)
    except ValueError as exc:
        if str(exc) == reason:
            return
        raise
    raise AssertionError('Unexpected acceptance, expected '+reason)


def run(path):
    report = read_report(path)
    verify([report])
    rejected([], 'missing report')
    rejected([report, report], 'reused orphan')
    second = dict(report, **{field: f'{i:064x}' for i, field in enumerate(IDENTIFIERS, 1)})
    verify([report, second])
    for field in IDENTIFIERS:
        rejected([report, dict(second, **{field: report[field]})], 'reused '+field)
    a, b, c = report['outputs']
    cases = [
        (dict(network='main'), 'incorrect network'),
        (dict(hardware=True), 'incorrect hardware'),
        (dict(provider=0), 'incorrect provider'),
        (dict(synthetic_terms=False), 'incorrect synthetic_terms'),
        (dict(crash_rollback=False), 'incorrect crash_rollback'),
        (dict(disagreement_held=False), 'incorrect disagreement_held'),
        (dict(payment_count=True), 'incorrect payment_count'),
        (dict(payment_count=2), 'incorrect payment_count'),
        (dict(stages=report['stages'][:3]), 'incorrect stages'),
        (dict(fees=float(report['fees'])), 'incorrect fees'),
        (dict(transfer_cost=0), 'incorrect transfer_cost'),
        (dict(minimum=1), 'incorrect minimum'),
        (dict(fee_bps=10000), 'incorrect fee_bps'),
        (dict(outputs=[float(a), b, c]), 'expected three integer amounts'),
        (dict(outputs=[a, b, c, 0]), 'expected three integer amounts'),
        (dict(outputs=[a, b, c+1]), 'unbalanced payment'),
        (dict(outputs=[a-1, b, c+1]), 'retained amount'),
        (dict(outputs=[b, a, c]), 'wrong split or threshold'),
        (dict(spent_to=report['spent_to']+1), 'recipient spend'),
        (dict(coinbase=report['genesis']), 'reused coinbase'),
        (dict(block='0'*64), 'reused block'),
        (dict(spend='xyz'), 'invalid spend'),
        (dict(confirmation=report['previous_confirmation']), 'reused confirmation'),
        (dict(unexpected=True), 'unexpected report fields'),
    ]
    for change, reason in cases:
        rejected([dict(report, **change)], reason)
    with tempfile.TemporaryDirectory() as folder:
        bad = Path(folder)/'invalid.json'
        for raw, reason in [('{"hardware":true,'+json.dumps(report)[1:], 'duplicate JSON key'),
                            (' '*4097, 'oversize report')]:
            bad.write_text(raw)
            rejected(map(read_report, [bad]), reason)
    print('PASS', len(cases)+len(IDENTIFIERS)+4, 'invalid reports or report sets rejected')


if __name__ == '__main__':
    run(Path(sys.argv[1]))
