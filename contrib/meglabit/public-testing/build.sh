#!/bin/bash
set -euo pipefail
test "$(id -u)" -ne 0
if [[ $# -lt 1 || $# -gt 2 || ($# -eq 2 && $2 != --with-zmq) ]]; then
  echo 'Usage: build.sh NEW_BUILD_DIRECTORY [--with-zmq]' >&2
  exit 2
fi
build_zmq=OFF
if [[ ${2:-} == --with-zmq ]]; then
  pkg-config --exists libzmq || {
    echo 'ZeroMQ build requires pkg-config and libzmq3-dev on Ubuntu.' >&2
    exit 1
  }
  build_zmq=ON
fi
source_dir=$(realpath "$(dirname "$0")/../../..")
output=$(realpath -m -- "$1")
test ! -e "$output"
mkdir -- "$output"
libevent_args=(--work "$output/libevent")
if [ -n "${MEGB_LIBEVENT_ARCHIVE:-}" ]; then
  libevent_args+=(--archive "$MEGB_LIBEVENT_ARCHIVE")
fi
if [ "${MEGB_LIBEVENT_TESTS:-0}" = 1 ]; then
  libevent_args+=(--run-upstream-tests)
fi
python3 -IB "$source_dir/contrib/meglabit/public-testing/libevent.py" "${libevent_args[@]}"
blst_args=(--work "$output/blst")
if [ -n "${MEGB_BLST_ARCHIVE:-}" ]; then
  blst_args+=(--archive "$MEGB_BLST_ARCHIVE")
fi
python3 -IB "$source_dir/contrib/meglabit/public-testing/blst.py" "${blst_args[@]}"

# The project configures a second native build for its code generators.
# Export discovery paths so that build uses the pinned dependency too.
export CMAKE_PREFIX_PATH="$output/libevent/prefix${CMAKE_PREFIX_PATH:+:$CMAKE_PREFIX_PATH}"
export PKG_CONFIG_PATH="$output/libevent/prefix/lib/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"
cmake -S "$source_dir" -B "$output" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_FLAGS_RELEASE=-O1 -DCMAKE_CXX_FLAGS_RELEASE=-O1 \
  -DBUILD_BITCOIN_QT=OFF -DBUILD_BITCOIN_WALLET=ON -DBUILD_BITCOIN_ZMQ="$build_zmq" \
  -DENABLE_UPNP=OFF -DENABLE_NATPMP=OFF -DENABLE_QRCODE=OFF \
  -DENABLE_HARDENING=ON -DENABLE_MAN=OFF -DENABLE_TEST=ON \
  -DMEGB_BLST_DIR="$output/blst/blst-e7f90de551e8df682f3cc99067d204d8b90d27ad" \
  -DEvent_INCLUDE_DIR="$output/libevent/prefix/include" \
  -DEvent_event_LIBRARY="$output/libevent/prefix/lib/libevent.a" \
  -DEvent_pthreads_LIBRARY="$output/libevent/prefix/lib/libevent_pthreads.a" \
  -DEvent_VERSION=2.1.13-stable
cmake --build "$output" -j2 --target bitcoind bitcoin-cli meglabit-proof
python3 -B "$source_dir/contrib/devtools/security-check.py" \
  "$output/src/meglabitd" "$output/src/meglabit-cli" "$output/src/meglabit-proof"
python3 -IB - "$output/src/meglabitd" "$output/src/meglabit-cli" "$output/src/meglabit-proof" <<'PY'
from pathlib import Path
import re
import subprocess
import sys
output = Path(sys.argv[1]).parents[1]
for cache in (output/'CMakeCache.txt',output/'native/CMakeCache.txt'):
    values = dict(re.findall(r'^([A-Za-z_][A-Za-z0-9_]*):[^=\r\n]+=([^\r\n]*)$',cache.read_text(),re.MULTILINE))
    for name, relative in {'Event_INCLUDE_DIR':'include',
            'Event_event_LIBRARY':'lib/libevent.a','Event_pthreads_LIBRARY':'lib/libevent_pthreads.a'}.items():
        if values.get(name) != str(output/'libevent/prefix'/relative):
            raise SystemExit('Unexpected libevent discovery in '+str(cache))
for program in sys.argv[1:]:
    dynamic = subprocess.run(['readelf','-d',program],capture_output=True,text=True,check=True).stdout
    if re.search(r'Shared library:\s+\[libevent',dynamic):
        raise SystemExit('Unexpected system libevent dependency: '+program)
PY
if [[ "$build_zmq" == ON ]]; then
  # Check the daemon itself. CMake can disable optional components during discovery.
  daemon_help=$("$output/src/meglabitd" -help)
  if [[ "$daemon_help" != *-zmqpubhashblock* ]]; then
    echo 'The built daemon does not advertise ZeroMQ support.' >&2
    exit 1
  fi
fi
