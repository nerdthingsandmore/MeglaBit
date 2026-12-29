# Contributing

Start with the [README](README.md) and [testing guide](doc/meglabit/public-testing.md).
Source reviews, local test results and reproducible bug reports are welcome.

For a bug, include the commit, Ubuntu version, command, expected result and
actual result. Keep logs short and remove private information. Use
[private reporting](SECURITY.md) for security problems.

Keep pull requests focused. Explain what changed and how you tested it.
Run `python3 -IB contrib/meglabit/check_qa.py` and the relevant local tests.
Changes to consensus, network identity or dependencies need a separate review.

Preserve existing copyright and license notices. The
[upstream contribution guide](doc/upstream-CONTRIBUTING.md) is available for
reference.
