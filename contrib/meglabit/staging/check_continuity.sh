#!/bin/bash
# Put both the resolver and the test nodes in a disposable namespace.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
test "$(id -u)" -ne 0
sudo -n unshare --net --mount --propagation private -- bash -euc '
  ip link set lo up
  test -z "$(ip route show default)"
  test -z "$(ip -6 route show default)"
  sysctl -q -w net.ipv4.ip_unprivileged_port_start=53
  mount -t tmpfs -o size=4m,nosuid,nodev,noexec tmpfs /mnt
  printf "nameserver 127.0.0.1\noptions attempts:1 timeout:1\n" > /mnt/resolv.conf
  mount --bind /mnt/resolv.conf /etc/resolv.conf
  exec runuser -u "$1" -- timeout 650 python3 -B test/functional/feature_meglabit_continuity.py \
       --configfile="$PWD/build/megb-dev/test/config.ini" --samples="$2" --interval="$3"
' bash "$(id -un)" "${1:-4}" "${2:-1}"
