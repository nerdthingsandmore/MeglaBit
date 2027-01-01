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

## Testnet Stratum gateway

Build the gateway from the pinned CashStratum checkout using the dedicated overlay. The testnet binary pins the candidate genesis, accepts complete `meglabittest:` worker addresses, and requires solo mode with zero fee.

```sh
python3 -IB contrib/meglabit/mining/build_gateway.py \
  --source-checkout /path/to/pinned/cashstratum \
  --work ../meglabit-testnet-gateway --testnet
```

Use an explicit, unused loopback listen port for preflight. Use a separate testnet node with private RPC, a restricted mining identity and a testnet bootstrap address from a disposable wallet. The gateway integration exercise verifies correct and wrong-network backends, wallet RPC denial and templates that pay the worker address. It requires the candidate node build, the built testnet gateway, and a copy of the public mainnet proof to boot a disposable negative-test node inside the loopback namespace. See `contrib/meglabit/mining/testnet_gateway.py --help` for inputs.

Public rollout requires assigned seeds, outside tests of network separation and recovery, and a scheduled test window. The production gateway remains a separate build. A rental session requires the confirmed network, cost and window.
