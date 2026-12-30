# Mainnet gateway preparation

This is candidate software for engineering review. Mainnet is not live and this
directory does not contain a production profile, public endpoint or credentials.
The published local-regtest release is unchanged.

The gateway uses CashStratum at the revision recorded in `gateway-source.json`,
with `cashstratum-mainnet.patch`. CashStratum and this patch are GPL v3 or later;
the license is included as `COPYING.cashstratum`. Node licensing is unchanged.

The public build accepts full `meglabit:` CashAddr payout addresses, optionally
followed by `.worker` or `_worker`. Labels contain 1–32 ASCII letters, digits,
hyphens or underscores. Generic usernames, other networks and invalid addresses
are refused. Password `x` works; it is not a wallet password. Each solo job pays
the valid miner address directly, with zero pool fee. This is not shared-pool
accounting and does not guarantee earnings. Stratum V1 and version negotiation
are in scope; Stratum V2 is disabled in this build.

The backend must report `main`, prefix `meglabit`, and the exact accepted
commitment and genesis hashes. Those hashes are public identity data, not
passwords. A gateway with wrong identity data refuses to become ready. The
build refuses pooled, proxy, remote and node modes, and nonzero fees.

## Build without changing an existing checkout

Use Ubuntu 24.04 x86-64, Python 3.12, the CashStratum build dependencies, Git,
Autotools, libzmq development headers and a normal user account. The build script does not install packages
or change an existing checkout. Keep builds bounded on shared servers.

```sh
git clone https://github.com/cashstratum/cashstratum.git cashstratum-upstream
git -C cashstratum-upstream cat-file -t 6ff40293a0aa6c80da50942aece7c931e5e90aad
python3 -IB contrib/meglabit/mining/build_gateway.py \
  --source-checkout cashstratum-upstream --work /tmp/megb-gateway-build
```

Use a new work directory. The script extracts the pinned Git object, checks the
patch hash, applies it, builds a hardened binary and runs the native tests.
Modified and untracked checkout files are excluded. The private result and log
stay in the work directory. Building starts no service and opens no public port.

## Check node interoperability

Build the explicit node fixture targets described in
`doc/meglabit/mainnet-profile.md`, then run this from the node source directory:

```sh
sudo unshare --net -- bash -c '
  set -euo pipefail
  ip link set lo up
  exec runuser -u "$1" -- python3 -IB \
    contrib/meglabit/mining/mainnet_gateway.py \
    --build "$2" --gateway "$3" --work "$4"
' _ "$(id -un)" /absolute/node/build \
  /tmp/megb-gateway-build/build/src/ckpool /tmp/megb-gateway-interop
```

The test requires an ordinary user in a namespace with loopback only. It uses
historical proof data, disposable wallets and proposal validation. It checks
two distinct payout addresses, valid height-one coinbases, restricted backend
credentials, invalid workers and wrong backend identities. It creates no
rewarded block and establishes no physical-miner or production-chain acceptance.

## Production preparation

The previously discussed 6 TH/s Nano 3S is a planning reference, not measured
connected capacity. At 6 TH/s, first-block bits `1a280830` would give an expected
wait of about 300 seconds; that target has not been accepted into the production
profile. Random block discovery has no guaranteed maximum wait. Confirm actual
capacity before freezing work settings and the future beacon commitment.

The canonical production profile and a proof from its future round must be
accepted and verified before starting nodes. The normal daemon and proof tool
still refuse mainnet while that compiled profile is absent. A fixture executable
must never be deployed to a real network.

Keep node RPC on loopback and disable wallets on seed/mining nodes. Use a separate
mining RPC identity. The tested RPC whitelist is:

```text
getblockchaininfo,getblockhash,getblocktemplate,getblockcount,getbestblockhash,getblockheader,getrawtransaction,decoderawtransaction,submitblock
```

Keep administrator cookie access separate. The mining identity must be refused
wallet methods and incorrect passwords. Store its generated password outside
source and public guides. Restrict pool control sockets to the service account.

An explicitly bounded `maxtipage=172800` bootstrap policy was checked with a
one-day delayed historical fixture. It is not a permanent stale-chain bypass or
a change to proof-of-work validation. Clear or review it after bootstrap; a delay
beyond that window requires checking chain health and timing before proceeding.

After final profile acceptance, roll out to the three existing regions, verify
matching genesis/commitment/tip and peer replies, then issue the real connection
fields. Public Stratum DNS must resolve to the gateway without an HTTP proxy.
Confirm reachability from a different network before telling miners to connect.
Hardware checks must record accepted and rejected shares, accepted block identity,
peer propagation and eventual spendable reward. Do not classify proposal tests as
mined blocks or publish placeholder connection values as usable instructions.
