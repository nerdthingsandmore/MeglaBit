# Contributing to MeglaBit

Read [the scope](README.md) and [local testing guide](doc/meglabit/public-testing.md)
first. Ordinary source review and local regtest reports are welcome through
this repository. Connected testnet and production release participation remain closed.

For an ordinary bug, include the exact source commit, Ubuntu version, build
command, expected result, actual result and a short redacted reproduction.
The issue templates separate bug reports from successful testing receipts.
Use [private security reporting](SECURITY.md) for sensitive findings.

Keep changes focused. Run `python3 -IB contrib/meglabit/check_qa.py` and the
appropriate native and local functional tests. Never test with real funds or
existing wallet folders. Changes to consensus, public network identity,
dependencies and release artifacts require their own explicit review.

Preserve upstream copyright and license notices. The
[upstream guide](doc/upstream-CONTRIBUTING.md) is retained for reference.
