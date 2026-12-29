#!/bin/bash
# New Jersey staging only. Read-only probes require non-interactive sudo.
set -euo pipefail
for unit in megb-index.service megb-regional.service megb-refresh.timer; do
    systemctl is-active --quiet "$unit"
done
test "$(systemctl show megb-refresh -p Result --value)" = success
test "$(systemctl show megb-refresh -p User --value)" = megb-render
test "$(systemctl show megb-index -p User --value)" = megb-index
sudo -n -u megb-render test ! -r /var/lib/megb-index/regtest/.cookie
sudo -n -u megb-index test ! -w /var/cache/megb-page
sudo -n -u megb-render test ! -r /var/lib/megb-regional/regtest/.cookie
for path in /var/lib/{megb-index,megb-regional}/regtest/.cookie /etc/megb-links/{eu,sg}; do
    test "$(sudo -n stat -c %a "$path")" = 600
done
echo 'PASS identity separation and secret permissions'
for port in 29443 29444 29445 29541 29542 29543 29580; do
    test "$(ss -Hlnt4 "sport = :$port" | awk '{print $4}')" = "127.0.0.1:$port"
    test -z "$(ss -Hlnt6 "sport = :$port")"
done
for port in 29443 29543; do
    test "$(curl --noproxy '*' -sS --max-time 5 -o /dev/null -w '%{http_code}' -d '{}' "http://127.0.0.1:$port/")" = 401
done
echo 'PASS loopback bindings and unauthenticated RPC rejection'
cli=/opt/meglabit/regional/meglabit-cli
index_rpc(){ sudo -n -u megb-index "$cli" -regtest -datadir=/var/lib/megb-index -rpcport=29543 "$@"; }
for method in getnetworkinfo getpeerinfo getblocktemplate; do
    if response=$(index_rpc "$method" 2>&1); then exit 1; fi
    [[ "$response" == *'HTTP error 403'* ]]
done
echo 'PASS excluded RPC methods rejected'
tip=$(index_rpc getbestblockhash)
test "$tip" = "$(sudo -n "$cli" -regtest -datadir=/var/lib/megb-regional getbestblockhash)"
test "$(sudo -n "$cli" -regtest -datadir=/var/lib/megb-regional getconnectioncount)" -ge 3
test "$(curl --noproxy '*' -sS --max-time 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:29580/.cookie)" = 404
curl --noproxy '*' -fsS --max-time 5 http://127.0.0.1:29580/ | grep -F "$tip" >/dev/null
test "$(( $(date +%s) - $(stat -c %Y /var/cache/megb-page/index.html) ))" -lt 90
test "$(cat /sys/fs/cgroup/megbexplorer.slice/memory.max)" = 1073741824
test "$(cat /sys/fs/cgroup/megbexplorer.slice/cpu.max)" = '50000 100000'
echo "PASS resource limits and recent matching explorer tip $tip"
