# Mainnet explorer preflight

This command prepares a separate mainnet history index and queries it locally. Use a wallet-free MeglaBit node, with RPC bound to loopback. Configure a dedicated RPC user with only getblockchaininfo, getblockhash, getblockcount, getbestblockhash and getblock. Keep its username and password in a mode-0600 file as a single username:password line. Use a separate, private directory for the SQLite index.

```sh
python3 -IB contrib/meglabit/staging/mainnet_index.py \
  --rpc-auth-file /path/to/private/explorer-rpc.auth \
  --rpc-port 19332 \
  --index /path/to/private/mainnet-history.sqlite \
  --query /v1/tip --query /v1/blocks/0 --query /v1/transactions
```

The preflight checks the RPC chain, CashAddr prefix, production commitment, genesis and synchronization before writing. Mainnet and regtest databases use different SQLite application IDs. The regtest view keeps its original address prefix and snapshot behavior.

## Browse the local view

Add `--observation-output /path/to/private/mainnet-observation.json` to the index command. It publishes the verified tip and observation time after synchronization. Refresh it on a schedule shorter than two minutes. Start the browser view as a separate user with read-only access to the SQLite index and observation. This process needs no node RPC credential.

```sh
python3 -IB contrib/meglabit/staging/mainnet_portal.py \
  --index /path/to/private/mainnet-history.sqlite \
  --observation /path/to/private/mainnet-observation.json \
  --port 17480
```

Open `http://127.0.0.1:17480/` on the same machine. Use block height, a block hash, a transaction hash, or a full `meglabit:` address. Search results reflect the confirmed index. An unspent address balance can include immature mining rewards. If the observation is stale or the two files disagree about the tip, the view hides chain details until refresh. This view listens on loopback only.

## Rehearse HTTPS and recovery

After refreshing an actual height-zero index, run the HTTPS preflight as an ordinary user in a loopback-only network namespace. It uses a temporary local CA and Nginx proxy. The tool checks the live genesis snapshot through TLS and uses a separate synthetic index for concurrent reads, tip replacement and backend restart.

```sh
python3 -IB contrib/meglabit/staging/check_mainnet_explorer_https.py \
  --genesis-index /path/to/private/mainnet-history.sqlite \
  --genesis-observation /path/to/private/mainnet-observation.json
```

Before serving public requests, provision the dedicated explorer VPS, install its public TLS certificate, and repeat the load and recovery checks on that host. Compare confirmed history with an independent node. The synthetic workload sizes a private rehearsal and does not establish public capacity.
