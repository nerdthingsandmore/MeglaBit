#!/bin/bash
# Build and package a pinned private Ubuntu wallet with stable source paths.
set -euo pipefail
umask 077
test "$(id -u)" -ne 0
test "$#" -eq 3 || { echo 'Usage: build_wallet.sh LOCAL_REPOSITORY FULL_COMMIT NEW_DIRECTORY' >&2; exit 2; }
repo=$(realpath -- "$1")
revision=$2
[[ $revision =~ ^[a-f0-9]{40}$ ]]
out=$(realpath -m -- "$3")
[[ $out =~ ^[a-zA-Z0-9._/-]+$ ]]
mkdir -- "$out"
cd "$out"
export LC_ALL=C TZ=UTC CC=/usr/bin/gcc CXX=/usr/bin/g++ CCACHE_DISABLE=1
unset CFLAGS CXXFLAGS CPPFLAGS LDFLAGS CMAKE_GENERATOR CMAKE_TOOLCHAIN_FILE
git init -q source
git -C source fetch -q --no-tags --depth=1 "file://$repo" "$revision"
git -C source checkout --detach -q FETCH_HEAD
git -C source config core.abbrev 12
test "$(git -C source rev-parse HEAD)" = "$revision"
SOURCE_DATE_EPOCH=$(git -C source log -1 --format=%ct)
export SOURCE_DATE_EPOCH
printf '%s\n' "$revision" > SOURCE
printf '%s\n' "$SOURCE_DATE_EPOCH" > EPOCH
map="-ffile-prefix-map=$out=/usr/src/meglabit"
cmake -S source -B source/build/megb-dev -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_C_FLAGS="$map" -DCMAKE_CXX_FLAGS="$map" \
    -DCMAKE_C_FLAGS_RELEASE=-O1 -DCMAKE_CXX_FLAGS_RELEASE=-O1 \
    -DBUILD_BITCOIN_QT=ON -DBUILD_BITCOIN_WALLET=ON -DENABLE_QRCODE=ON \
    -DENABLE_HARDENING=ON -DENABLE_MAN=OFF -DENABLE_TEST=ON
cmake --build source/build/megb-dev -j2 --target bitcoind bitcoin-cli bitcoin-qt test_bitcoin-qt
test -z "$(git -C source status --porcelain)"
grep -Fx "#define BUILD_SUFFIX ${revision:0:12}" source/build/megb-dev/src/obj/build.h
sha256sum source/build/megb-dev/src/{meglabitd,meglabit-cli} \
    source/build/megb-dev/src/qt/meglabit-qt > binaries.sha256
(cd source && bash contrib/meglabit/desktop/package.sh "$out/package")
sha256sum -c binaries.sha256
