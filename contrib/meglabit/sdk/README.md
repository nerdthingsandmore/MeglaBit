# Developer examples

These examples use Python's standard library and the built MeglaBit CLI.
They are source examples, not a stable language package or binary SDK.
They do not request keys, send payments or connect to a public blockchain.

Start with https://meglabit.org/testing and the tagged Ubuntu source preview.
The full local developer recipe is in the public testing kit's DEVELOPERS.md.

Read the public release snapshot:

```sh
python3 -IB contrib/meglabit/sdk/release_metadata.py
```

The client sends a descriptive User-Agent, uses normal HTTPS certificate
verification, allows no redirects, sets a timeout and bounds the JSON body.
It checks the versioned contract and explicit availability flags. Checksums
remain unsigned integrity records. No files are downloaded or executed.

Read your own disposable node after following the kit's startup recipe:

```sh
python3 -IB contrib/meglabit/sdk/rpc_readonly.py \
  --cli /absolute/path/meglabit-preview-build/src/meglabit-cli \
  --datadir /absolute/path/to/your/disposable-demo --rpcport 18499
```

The built client handles the local RPC cookie. Do not copy credentials into
the command or expose RPC on another interface. Keep the full network-prefixed
CashAddr address and use native encrypted backups. Third-party key interchange
remains deferred.

The public metadata describes a reviewed release snapshot, not current chain
state. Public testnet, mining, mainnet and binary releases remain closed.
See https://meglabit.org/developers for the API contract and current SDK scope.
