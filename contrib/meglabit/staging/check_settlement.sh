#!/bin/bash
# Private software test. Use a new output directory to avoid mixing runs.
set -euo pipefail
umask 077
test "$(id -u)" -ne 0
test "$#" -eq 1
out=$(realpath -m -- "$1")
mkdir -- "$out"
cd "$(dirname "$0")/../../.."
config=${MEGB_TEST_CONFIG:-"$PWD/build/megb-dev/test/config.ini"}
test -r "$config"
scratch=$(mktemp -d /dev/shm/megb-settlement.XXXXXXXX)
trap 'rm -rf -- "$scratch"' EXIT
sudo -n unshare --net -- bash -euc '
    ip link set lo up
    exec runuser -u "$1" -- timeout 180 python3 -B test/functional/feature_meglabit_settlement.py \
        --configfile="$2" --tmpdir="$3/trial"
' bash "$(id -un)" "$config" "$scratch" >"$scratch/run.log" 2>&1 || {
    echo 'Private trial failed. No report saved.' >&2
    exit 1
}
grep -q 'Tests successful' "$scratch/run.log"
test ! -e "$scratch/trial"
sed -n 's/^.*SETTLEMENT //p' "$scratch/run.log" >"$scratch/report.json"
python3 -IB contrib/meglabit/staging/verify_settlement.py "$scratch/report.json"
python3 -B contrib/meglabit/staging/test_settlement.py "$scratch/report.json"
grep -E ' PASS |Tests successful' "$scratch/run.log" >"$out/checks.log"
mv "$scratch/report.json" "$out/report.json"
cat "$out/checks.log"
