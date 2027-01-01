# MeglaBit Testnet preflight

This headless candidate uses `-meglabit-testnet`. Its chain and CashAddr prefix are `meglabittest`. It has a pinned zero-reward genesis, distinct disk and P2P message identifiers, separate address and key versions, and the `meglabittest` data directory.

| Setting | Candidate value |
| --- | --- |
| Genesis | `0fcb8de9538b6ed92fb5bc9c794b392e9d762b7d3753e7fa714fd17755f62a36` |
| P2P / RPC / onion metadata ports | 19433 / 19432 / 19434 |
| Block one work bits | `1b019999` |
| Target spacing / ASERT half-life | 300 / 7200 seconds |
| Genesis reward | Zero |

Run preflight on disposable data with a private network namespace. Use separate directories and unused ports for two nodes. Use neither the mainnet proof nor production wallet data on testnet. RPC should authenticate locally.

```bash
mkdir -m 700 ../testnet-a ../testnet-b
../meglabit-build/src/meglabitd -meglabit-testnet -daemon \
  -datadir="$PWD/../testnet-a" -rpcport=19432 -port=19433 \
  -bind=127.0.0.1:19433 -connect=0 -dnsseed=0 -discover=0 \
  -listenonion=0 -upnp=0 -natpmp=0 -disablewallet=1
../meglabit-build/src/meglabitd -meglabit-testnet -daemon \
  -datadir="$PWD/../testnet-b" -rpcport=19436 -port=19437 \
  -listen=0 -connect=127.0.0.1:19433 -dnsseed=0 -discover=0 \
  -listenonion=0 -upnp=0 -natpmp=0 -disablewallet=1
cli=(../meglabit-build/src/meglabit-cli -meglabit-testnet
     -datadir="$PWD/../testnet-a" -rpcport=19432)
"${cli[@]}" -rpcwait getblockchaininfo
"${cli[@]}" getconnectioncount
"${cli[@]}" getblocktemplate
```

Wait for a peer connection before requesting the template. Compare block zero with the candidate genesis and verify that the first template uses the testnet work bits. Stop each daemon using its own data directory and RPC port. The built-in seed list is empty at preflight.

Public rollout requires assigned seeds, outside tests of network separation and recovery, and a testnet Stratum gateway that checks chain identity and only accepts complete testnet payout addresses. The existing production gateway checks mainnet identity. A rental session requires the confirmed network, cost and window.
