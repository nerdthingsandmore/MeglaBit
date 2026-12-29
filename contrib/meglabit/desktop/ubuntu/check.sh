#!/bin/bash
# Download and verify the test packages as a regular user. Nothing is installed.
set -euo pipefail
test "$(id -u)" -ne 0
test "$#" = 2 || { echo 'Usage: check.sh /path/to/wallet.tar.gz new-output-dir'; exit 2; }
src=$(cd "$(dirname "$0")" && pwd)
archive_path=$(realpath -e "$1")
pkg=meglabit-qt-regtest-linux-x86_64
pin=2485d5b639a0285846a847e93a25054bd40a6220a6a2bde6e4d604ea2c50d6a8
mkdir -m700 "$2"
cd "$2"
# Keep the outer directory private. The separate, unprivileged account inside
# the disposable root must be able to traverse its own tree and read the tests.
umask 022
cp "$archive_path" wallet.tar.gz
echo "$pin  wallet.tar.gz" |sha256sum -c -
tar -xOf wallet.tar.gz "$pkg/RUNTIME.txt" >original.tsv
mkdir -p resolvecache/partial printcache/partial
touch empty.status
packages=(xvfb xauth xdotool scrot python3 dash bash coreutils x11-xkb-utils fonts-dejavu-core sed grep findutils xkb-data libgl1-mesa-dri x11-utils util-linux fontconfig)
args=(--no-install-recommends -o Dir::State::status="$PWD/empty.status" -o Dir::Cache::archives="$PWD/resolvecache" -o Debug::NoLocking=1 --download-only -y)
mapfile -t runtime < <(cut -f1 original.tsv)
apt-get "${args[@]}" -o Dir::Cache::archives="$PWD/printcache" --print-uris install "${runtime[@]}" "${packages[@]}" >deps.out
while read -r archive; do
  if test -f "/var/cache/apt/archives/$archive" && ! test -e "resolvecache/$archive"; then
    cp "/var/cache/apt/archives/$archive" resolvecache/
  fi
done < <(awk '/^\x27/ {print $2}' deps.out)
apt-get "${args[@]}" -o Acquire::Retries=1 install "${runtime[@]}" "${packages[@]}" >download.log 2>&1 || { tail -5 download.log |cut -c1-138; exit 1; }
tail -3 download.log
/usr/bin/python3 -IB "$src/buildroot.py"
mkdir -p fresh/opt/megb fresh/{tmp,proc,run,dev,sys}
tar -xzf wallet.tar.gz -C fresh/opt/megb --strip-components=1
install -m644 "$src/../../check_desktop.py" fresh/opt/check_desktop.py
install -m644 "$src/offline.py" fresh/opt/offline.py
test -e fresh/usr/bin/awk || ln -s mawk fresh/usr/bin/awk
printf 'root:x:0:0:root:/root:/bin/sh\nnobody:x:65534:65534:guest:/tmp/home:/bin/sh\n' >fresh/etc/passwd
printf 'root:x:0:\nnogroup:x:65534:\n' >fresh/etc/group
test -e fresh/etc/hosts || printf '127.0.0.1 localhost\n' > fresh/etc/hosts
cat >fresh/opt/run <<'INNER'
set -euo pipefail
umask 077
test "$(id -u)" -ne 0
export HOME=/tmp/home
mkdir -m700 "$HOME" /tmp/results
export XDG_RUNTIME_DIR=/tmp/runtime
mkdir -m700 "$XDG_RUNTIME_DIR"
test ! -d /home/node
test ! -x /usr/bin/gcc
test ! -x /usr/bin/git
python3 -IB -c 'import socket; assert socket.if_nameindex()==[(1,"lo")]; print("PASS fresh runtime, loopback only")'
cd /opt/megb
sha256sum -c SHA256SUMS
xvfb-run -a -e /tmp/xerror -s "-screen 0 1366x900x24 -nolisten tcp" python3 -IB /opt/offline.py
xvfb-run -a -e /tmp/xerror -s '-screen 0 1366x900x24 -nolisten tcp' python3 -IB /opt/check_desktop.py /opt/megb/meglabit-qt /opt/megb/meglabit-cli /opt/megb/meglabitd /tmp/results || { tail -15 /tmp/xerror; exit 1; }
test -s /tmp/results/request.png
echo "PASS fresh userspace Ubuntu desktop"
INNER
sudo -n systemd-run --quiet --collect --wait --pipe \
   -p "RootDirectory=$PWD/fresh" -p MountAPIVFS=yes -p PrivateDevices=yes \
   -p User=nobody -p Group=nogroup -p ProtectSystem=strict -p ProtectHome=yes \
   -p PrivateNetwork=yes -p PrivateIPC=yes -p ProtectKernelTunables=yes -p NoNewPrivileges=yes \
   -p 'TemporaryFileSystem=/tmp:mode=1777,size=240M' -p 'CapabilityBoundingSet=' \
   -p 'RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX AF_NETLINK' \
   -p 'RuntimeMaxSec=120' -p MemoryMax=1024M -p TasksMax=96 -p CPUQuota=100% /bin/bash /opt/run
