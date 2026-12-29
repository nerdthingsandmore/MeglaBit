# Ubuntu local testing guide

This guide walks through a local regtest on Ubuntu 24.04.
It does not connect you to MeglaBit Testnet, mainnet or an online mining pool.
Test coins have no monetary value.

## What you need

- Ubuntu 24.04 x86-64, an ordinary user account, approximately 4 GiB available
  memory and 4 GiB free disk for the source, build and temporary test data.
- The owner's source archive or repository and its expected source commit.
  Verify checksums through the agreed trusted channel before running code.
- Internet access to install Ubuntu build packages. The test itself uses only
  loopback. Use a disposable VM where practical. No ASIC or purchase is needed.

Never use an existing wallet, recovery phrase, production keys or real funds.
The remaining release work is listed in
[dependency status](dependency-status.md).

## 1. Open a terminal and install build packages

The following command uses Ubuntu's repositories. It does not install the Qt
desktop toolkit or automatic port-mapping libraries for this preview.

```sh
sudo apt-get update
sudo apt-get install build-essential cmake ninja-build git pkg-config python3 \
  python3-cryptography libboost-chrono-dev libboost-filesystem-dev \
  libboost-test-dev libboost-thread-dev libssl-dev \
  libgmp-dev zlib1g-dev libdb5.3++-dev
```

## 2. Open the verified source directory

Clone the source, then open its top-level directory:

```sh
git clone https://github.com/nerdthingsandmore/MeglaBit.git
cd MeglaBit
git rev-parse HEAD
```

It contains `README.md`, `CMakeLists.txt`, `src` and `contrib`. Keep the full
commit shown by the final command for your test report. If using a provided
source archive instead, verify its expected checksum before extracting it.
If using the prepared local Git bundle, follow the maintainer handoff to clone
it and compare `git rev-parse HEAD` with the recorded source commit.
The Git route is the locally verified build procedure. Binary equality between
Git and archive builds has not been established.

## 3. Build the node and command-line wallet

Paste this from the top-level source directory:

```sh
bash contrib/meglabit/public-testing/build.sh ../meglabit-preview-build
```

The output directory must be new. Wait for the build and executable security
checks to finish with exit code zero. The programs are
`../meglabit-preview-build/src/meglabitd` and `meglabit-cli` in that same folder.
There is no desktop GUI in this preview build. It disables Qt, UPnP, NAT-PMP
and ZeroMQ at compile time. This reduces optional dependencies and does not
replace the remaining dependency or independent security reviews.

Use the build script for this candidate. It retrieves the exact upstream
libevent 2.1.13 archive, verifies its pinned SHA-256 and compiles static
libraries inside the new build directory. Its source and library receipt
remain under that directory's `libevent` folder. System libraries are left
unchanged, and the script rejects a system-libevent link. Direct CMake builds
can select a different installed version and are outside this recipe's result.

## 4. Run the quick checks

```sh
python3 -IB contrib/meglabit/check_qa.py
```

Expect `PASS unit tests 88` for this snapshot. A different future commit may
have a different count. Any failed, skipped or incomplete check must be reported.

## 5. Run the local payment and recovery trial

```sh
python3 -IB contrib/meglabit/public-testing/smoke.py \
  --build ../meglabit-preview-build --work ../meglabit-demo-trial
```

The work directory must be new. The command starts disposable nodes, connects
them on loopback, generates local blocks and confirms two payments. It makes
an encrypted backup before a deposit, recovers that deposit in a fresh node,
refuses locked and wrong-passphrase attempts, confirms a return payment and
checks restart recovery. It also checks RPC authentication and the CLI.

Expect:

```text
PASS local regtest: two confirmed payments, restart and encrypted backup recovery at block 103.
```

The script stops its own nodes on success or failure. It keeps demo files and
`RESULT.json` in the work directory. The generated demo passphrase is never
printed and is intentionally discarded after the test. Those demo wallets and
the encrypted backup are for this automated trial only. Keep ordinary wallet
backup and recovery material separately when that feature is approved.

If the trial fails, keep the private work directory for diagnosis. Do not paste
raw logs or upload that directory. Retry with a different new directory after
fixing the reported issue. The script refuses to reuse or overwrite old data.

## 6. Report the result

Use the repository's Testing result form.
Include the source commit, Ubuntu version, build result, quick-check count and
the small `RESULT.json` receipt. For failures use the Bug report form and a short
redacted reproduction. Never include wallet files, the encrypted backup, RPC
cookies or unredacted logs. Follow [SECURITY.md](../../SECURITY.md) for sensitive
findings.

## What this test does not establish

It does not test public peer discovery, a physical ASIC, public pool settlement,
a public explorer, native Windows or macOS, production difficulty or a mainnet
genesis. It does not approve dependency security, release signing or launch.
The owner must separately approve the public testnet profile, software,
reporting route, endpoints and outside acceptance before a connected trial.
