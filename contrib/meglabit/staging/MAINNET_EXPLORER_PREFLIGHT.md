# Mainnet explorer preflight

This command prepares a separate mainnet history index and queries it locally. Use a wallet-free MeglaBit node, with RPC bound to loopback. Configure a dedicated RPC user with only getblockchaininfo, getblockhash, getblockcount, getbestblockhash and getblock. Keep its username and password in a mode-0600 file as a single username:password line. Use a separate, private directory for the SQLite index.

```sh
python3 -IB contrib/meglabit/staging/mainnet_index.py \
  --rpc-auth-file /path/to/private/explorer-rpc.auth \
  --rpc-port 19332 \
  --index /path/to/private/mainnet-history.sqlite \
  --query /v1/tip --query /v1/blocks/0 --query /v1/transactions
```

The preflight checks the RPC chain, CashAddr prefix, production commitment, genesis and synchronization before writing. Mainnet and regtest databases use different SQLite application IDs. The regtest snapshot and renderer use their existing test data and address prefix.

To look up a recorded transaction or address, use a full transaction hash or a full `meglabit:` address. Search results reflect the confirmed index. An unspent address balance can include immature mining rewards. The preflight does not read a mempool or publish a network listener.

Before serving public requests, repeat the read consistency, reorg recovery, large-index/response limits and latency tests on the assigned explorer VPS. The local preflight verifies the actual mainnet genesis at height zero. The history unit tests use synthetic confirmed outputs for address and transaction behavior.
