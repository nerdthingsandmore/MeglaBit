# ZeroMQ on local regtest

Install the normal Ubuntu build dependencies from the [tester guide](https://meglabit.org/testing#before-you-start), plus the ZeroMQ development library and Python subscriber package.

```sh
sudo apt-get install pkg-config libzmq3-dev python3-zmq
bash contrib/meglabit/public-testing/build.sh ../meglabit-zmq-build --with-zmq
```

From the source directory, start a disposable regtest node. Use an unused directory and ports. Both the node RPC and the ZeroMQ publisher are local.

```sh
mkdir -m 700 ../meglabit-zmq-demo
../meglabit-zmq-build/src/meglabitd -regtest -daemon \
  -datadir="$PWD/../meglabit-zmq-demo" -rpcport=18456 \
  -listen=0 -connect=0 -dnsseed=0 -discover=0 \
  -zmqpubhashblock=tcp://127.0.0.1:28332 \
  -zmqpubrawblock=tcp://127.0.0.1:28332 \
  -zmqpubhashtx=tcp://127.0.0.1:28332 \
  -zmqpubrawtx=tcp://127.0.0.1:28332
../meglabit-zmq-build/src/meglabit-cli -regtest \
  -datadir="$PWD/../meglabit-zmq-demo" -rpcport=18456 -rpcwait getzmqnotifications
```

In a second terminal in the same source directory, start the subscriber and leave it running.

```sh
python3 -B contrib/zmq/zmq_sub.py
```

Back in the first terminal, create a disposable wallet and generate one test block. The second terminal should print `HASH BLOCK` and `RAW BLOCK HEADER` for the new block. Generating a local regtest block and requesting a mining template are separate operations. See the [peer instructions](https://meglabit.org/testing#regtest-template-peer) for testing `getblocktemplate`.

```bash
cli=(../meglabit-zmq-build/src/meglabit-cli -regtest
     -datadir="$PWD/../meglabit-zmq-demo" -rpcport=18456)
"${cli[@]}" createwallet zmqtest
address=$("${cli[@]}" -rpcwallet=zmqtest getnewaddress)
"${cli[@]}" generatetoaddress 1 "$address"
"${cli[@]}" stop
```

Stop the subscriber with Ctrl+C. ZeroMQ sends local notifications and has no subscriber authentication in this setup. Keep the publisher bound to loopback. If a consumer misses messages, reconcile with the node over authenticated RPC.
