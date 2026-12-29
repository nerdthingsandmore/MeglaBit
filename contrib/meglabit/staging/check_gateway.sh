#!/bin/bash
# No external routes or credentials. All RPC identities and funds are temporary.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
test "$(id -u)" -ne 0
sudo -n unshare --net -- bash -euc '
    ip link set lo up
    test -z "$(ip route show default)"
    test -z "$(ip -6 route show default)"
    exec runuser -u "$1" -- timeout 150 python3 -B test/functional/feature_meglabit_gateway.py \
        --configfile="$PWD/build/megb-dev/test/config.ini"
' bash "$(id -un)"
