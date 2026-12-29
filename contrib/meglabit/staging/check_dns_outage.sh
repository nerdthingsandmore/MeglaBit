#!/bin/bash
# Private network and mount tables. No calls to the real zone or staging services.
set -euo pipefail
test "$(id -u)" -ne 0
test "$#" = 2 || { echo "Usage: $0 WALLET_TAR SEED_TAR" >&2; exit 2; }
script=$(realpath "$(dirname "$0")/check_dns_outage.py")
sudo -n unshare --net --mount --propagation private -- bash -euc '
  ip link set lo up
  test -z "$(ip route show default)"
  test -z "$(ip -6 route show default)"
  sysctl -q -w net.ipv4.ip_unprivileged_port_start=53
  mount -t tmpfs -o size=384m,nosuid,nodev,mode=1777 tmpfs /dev/shm
  printf "nameserver 127.0.0.1\noptions attempts:1 timeout:1\n" >/dev/shm/resolv.conf
  mount --bind /dev/shm/resolv.conf /etc/resolv.conf
  ulimit -c 0
  exec runuser -u "$1" -- timeout -k 10 180 python3 -IBu "$2" "$3" "$4"
' bash "$(id -un)" "$script" "$1" "$2"
