# MeglaBit

[![Local regtest](https://github.com/nerdthingsandmore/MeglaBit/actions/workflows/local-regtest.yml/badge.svg?branch=regtest-preview)](https://github.com/nerdthingsandmore/MeglaBit/actions/workflows/local-regtest.yml)

MeglaBit is a BCHN-derived blockchain in early development. This repository
lets you build the node and command-line wallet, send local test payments
and check encrypted wallet recovery. Mainnet nodes and public solo mining are active. The separate local-regtest preview uses test coins with no monetary value.

The local trial also checks that failed RPC cookie writes and publication errors
stop startup. The ordinary payment trial verifies successful cookie authentication.

Public resources: [downloads](https://meglabit.org/downloads), [tester guide](https://meglabit.org/testing), [miner guide](https://meglabit.org/mining) and [dated QA results](https://meglabit.org/reports/qa-20261230-v1.txt). Source and local testing are open; a connected public testnet, public mining and signed binary installers are separate release steps.

This source contains the owner-requested production profile. Its commitment was
published before drand Quicknet round 35287912 on 30 December 2026 at 21:45 UTC.
The actual signed round and canonical genesis verified on all three servers.
Starting mainnet requires the exact round's verified
`mainnet.proof`; historical fixtures are refused. See
[the production profile](doc/meglabit/mainnet-production.json),
[profile verification](doc/meglabit/mainnet-profile.md) and
[gateway preparation](contrib/meglabit/mining/README.md).
The old tagged regtest preview and its downloads remain unchanged. This source
activation is unsigned; owner release signing and independent acceptance are not
being claimed. See [the live mining guide](https://meglabit.org/mining) for the three verified Stratum endpoints, full-address worker format and password `x`. Physical ASIC and spendable-reward acceptance remain pending.

## Build and test

Use **Ubuntu 24.04 x86-64** with a regular user account. Allow about 4 GiB of
available memory and 4 GiB of free disk space.

Open Terminal and run:

```sh
sudo apt-get update
sudo apt-get install build-essential cmake ninja-build git pkg-config python3 \
  python3-cryptography libboost-chrono-dev libboost-filesystem-dev \
  libboost-test-dev libboost-thread-dev libssl-dev \
  libgmp-dev zlib1g-dev libdb5.3++-dev
git clone https://github.com/nerdthingsandmore/MeglaBit.git
cd MeglaBit
git rev-parse HEAD
bash contrib/meglabit/public-testing/build.sh ../meglabit-preview-build
python3 -IB contrib/meglabit/check_qa.py
python3 -IB contrib/meglabit/public-testing/smoke.py \
  --build ../meglabit-preview-build --work ../meglabit-demo-trial
```

The build and demo directories must be new. Keep the commit printed by
`git rev-parse HEAD` for your test report.

You should see **88 quick checks pass**, followed by:

```text
PASS local regtest: two confirmed payments, restart and encrypted backup recovery at block 103.
```

The test connects nodes on your own machine. It sends two payments, restarts
the nodes, restores an encrypted backup and checks that a locked wallet or
wrong passphrase cannot spend. It stops its nodes when finished and writes
`RESULT.json` in the demo directory.

No ASIC, paid mining, server login or firewall change is needed. Use only the
disposable demo data. Its generated passphrase is discarded after the run;
these demo wallets are not for keeping funds.

The build downloads the pinned upstream libevent 2.1.13 security release,
checks its SHA-256 and builds static libraries inside your build directory.
It does not replace your system libevent. The script refuses an unexpected
system-libevent link. The remaining runtime and independent reviews stay open.

See the [full testing guide](doc/meglabit/public-testing.md) for the steps,
expected output and troubleshooting.

## Report your result

Open a [Testing result](https://github.com/nerdthingsandmore/MeglaBit/issues/new/choose)
with your commit, Ubuntu version and `RESULT.json`. If something fails, use
the Bug report form and include the command and a short, redacted error.

Keep wallet files, backups, passphrases, RPC cookies and raw logs private.
Report security problems through [private vulnerability reporting](https://github.com/nerdthingsandmore/MeglaBit/security/advisories/new).

## Current status

- Mainnet and the connected public testnet are offline.
- The tested build is the Ubuntu command-line node and wallet. Qt, UPnP,
  NAT-PMP and ZeroMQ are disabled for this build.
- A desktop wallet release still needs Qt updates and further dependency
  review. Existing desktop binaries are not included here.
- Native Windows and macOS releases are deferred.
- Independent security review and release signing remain open.

The [dependency notes](doc/meglabit/dependency-status.md) record the known
findings. A passing local test does not make this production-ready software.
Do not use production keys or real funds.

Follow [project progress](https://meglabit.org/roadmap).

## Website and developer examples

The [website source](web/README.md) includes the public testing hub, developer
reference and reviewed release metadata. The public-site workflow checks
responsive layouts, keyboard navigation and accessibility with pinned tooling.
[Developer examples](contrib/meglabit/sdk/README.md) use Python's standard
library and the built CLI. They are source examples, not a stable language SDK.
The immutable tagged source preview remains the supported local-test download.

Use the [complete Ubuntu tester guide](https://meglabit.org/testing) for setup
commands and expected results, or the [public miner guide](https://meglabit.org/mining)
for hardware preparation, pool-field examples and accepted-work checks.
Public mining remains closed; the illustrated settings are placeholders.

## Credits and license

MeglaBit is based on Bitcoin Cash Node v29.2.0, upstream commit
`07576013c91ff4a3a74acd85f189c69121cdad1b`. `SOURCE_PROVENANCE.json` records
the MeglaBit baseline and changes in this snapshot.

See [COPYING](COPYING) and the notices included with bundled components.
The [upstream README](doc/upstream-README.md) and
[contribution guide](doc/upstream-CONTRIBUTING.md) are kept for reference.
Their support channels and historical dependency tables belong to the
upstream project.
