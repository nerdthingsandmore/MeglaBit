#!/bin/bash
# Compile a pinned, wallet-free development build from a fresh, local Git checkout.
set -euo pipefail
test "$(id -u)" -ne 0
test "$#" -eq 3 || { echo "Usage: $0 LOCAL_REPOSITORY FULL_COMMIT NEW_DIRECTORY" >&2; exit 2; }
repo=$(realpath -- "$1")
rev=$2
[[ $rev =~ ^[a-f0-9]{40}$ ]]
out=$(realpath -m -- "$3")
[[ $out =~ ^[a-zA-Z0-9._/-]+$ ]]
mkdir -- "$out"
cd "$out"
export LC_ALL=C TZ=UTC CC=/usr/bin/gcc CXX=/usr/bin/g++ CCACHE_DISABLE=1
unset CFLAGS CXXFLAGS CPPFLAGS LDFLAGS CMAKE_GENERATOR CMAKE_TOOLCHAIN_FILE
git init -q source
git -C source fetch -q --no-tags --depth=1 "file://$repo" "$rev"
git -C source checkout --detach -q FETCH_HEAD
test "$(git -C source rev-parse HEAD)" = "$rev"
git -C source config core.abbrev 12
SOURCE_DATE_EPOCH=$(git -C source log -1 --format=%ct)
export SOURCE_DATE_EPOCH
printf '%s\n' "$rev" >SOURCE
printf '%s\n' "$SOURCE_DATE_EPOCH" >EPOCH
map="-ffile-prefix-map=$out=/usr/src/meglabit"
cmake -S source -B build -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_C_FLAGS="$map" -DCMAKE_CXX_FLAGS="$map" -DCMAKE_CXX_FLAGS_RELEASE=-O1 \
    -DBUILD_BITCOIN_WALLET=OFF -DBUILD_BITCOIN_QT=OFF -DBUILD_BITCOIN_ZMQ=OFF \
    -DENABLE_UPNP=OFF -DENABLE_NATPMP=OFF -DENABLE_HARDENING=ON \
    -DENABLE_TEST=OFF -DENABLE_MAN=OFF
cmake --build build -j2 --target bitcoind bitcoin-cli
test -z "$(git -C source status --porcelain)"
grep -Fx "#define BUILD_SUFFIX ${rev:0:12}" build/src/obj/build.h
python3 -B source/contrib/devtools/security-check.py build/src/{meglabitd,meglabit-cli}
sha256sum build/src/{meglabitd,meglabit-cli} >binaries.sha256
sha256sum -c binaries.sha256
