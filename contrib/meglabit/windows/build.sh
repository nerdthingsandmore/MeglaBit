#!/bin/bash
# Build a local x64 regtest bundle on a Linux MinGW POSIX host.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
host=x86_64-w64-mingw32
jobs=${JOBS:-2}
"$host-g++" -v 2>&1 | grep 'Thread model: posix'
make -C depends HOST="$host" JOBS="$jobs" NO_ZMQ=1 NO_NATPMP=1 NO_UPNP=1 NO_JEMALLOC=1 install
cmake -S . -B build/megb-win -G Ninja \
    -DCMAKE_TOOLCHAIN_FILE="$PWD/cmake/platforms/Win64.cmake" \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_FLAGS_RELEASE=-O1 \
    -DBUILD_BITCOIN_QT=ON -DENABLE_QRCODE=ON -DBUILD_BITCOIN_WALLET=ON \
    -DENABLE_TEST=OFF -DBUILD_BITCOIN_SEEDER=OFF -DBUILD_BITCOIN_ZMQ=OFF \
    -DENABLE_UPNP=OFF -DENABLE_NATPMP=OFF -DENABLE_MAN=OFF
cmake --build build/megb-win -j"$jobs" --target bitcoind bitcoin-cli bitcoin-qt
