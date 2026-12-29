#!/bin/bash
set -euo pipefail
test "$(id -u)" -ne 0
test "$#" -eq 1 || { echo 'Usage: build.sh NEW_BUILD_DIRECTORY' >&2; exit 2; }
source_dir=$(realpath "$(dirname "$0")/../../..")
output=$(realpath -m -- "$1")
test ! -e "$output"
mkdir -- "$output"
cmake -S "$source_dir" -B "$output" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_FLAGS_RELEASE=-O1 -DCMAKE_CXX_FLAGS_RELEASE=-O1 \
  -DBUILD_BITCOIN_QT=OFF -DBUILD_BITCOIN_WALLET=ON -DBUILD_BITCOIN_ZMQ=OFF \
  -DENABLE_UPNP=OFF -DENABLE_NATPMP=OFF -DENABLE_QRCODE=OFF \
  -DENABLE_HARDENING=ON -DENABLE_MAN=OFF -DENABLE_TEST=ON
cmake --build "$output" -j2 --target bitcoind bitcoin-cli
python3 -B "$source_dir/contrib/devtools/security-check.py" \
  "$output/src/meglabitd" "$output/src/meglabit-cli"
