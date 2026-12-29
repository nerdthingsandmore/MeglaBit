#!/bin/bash
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
out=$(realpath -m "${1:?Specify output directory}")
mkdir -p "$out"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export HOME=$tmp XDG_CONFIG_HOME=$tmp/config XDG_RUNTIME_DIR=$tmp/runtime
mkdir -m700 "$XDG_RUNTIME_DIR"
export QT_QPA_PLATFORM=xcb MEGB_QR_TEST_FILE="$tmp/request.png"
timeout 180 xvfb-run -a build/megb-dev/src/qt/test/test_bitcoin-qt >"$out/qt.log" 2>&1
expected=$(sed -n 's/^.* MEGB_URI //p' "$out/qt.log")
test -n "$expected"
actual=$(zbarimg --quiet --raw "$tmp/request.png" 2>"$out/scan.log")
test "$actual" = "$expected"
printf '%s\n' "$actual" > "$out/decoded-uri.txt"
echo 'QR scan matched the displayed URI'
