#!/bin/bash
set -euo pipefail
umask 077
if [ "$#" = 0 ]; then
    dest=$(mktemp)
    trap 'unlink "$dest"' EXIT
    sudo -n -u megb-render python3 -IB /opt/meglabit/explorer/restore_index.py backup >"$dest"
    sha=$(sha256sum "$dest" |cut -d' ' -f1)
    sudo -n install -d -m700 /var/backups/megb-index
    file=/var/backups/megb-index/"$sha".sqlite
    if ! sudo -n test -f "$file"; then sudo -n install -m600 "$dest" "$file"; fi
elif [ "$#" = 1 ] && [[ $1 =~ ^[0-9a-f]{64}$ ]]; then
    sha=$1
    file=/var/backups/megb-index/"$sha".sqlite
else
    echo 'Expected a trusted SHA-256 digest or no arguments' >&2
    exit 2
fi
sudo -n sha256sum "$file"
sudo -n systemd-run --wait --pipe --quiet --collect -p DynamicUser=yes \
  -p Slice=megbexplorer.slice -p ProtectSystem=strict -p ProtectHome=yes \
  -p PrivateTmp=yes -p PrivateDevices=yes -p NoNewPrivileges=yes \
  -p IPAddressDeny=any -p IPAddressAllow=localhost -p RuntimeMaxSec=120 \
  -p LoadCredential=snapshot:"$file" -p LoadCredential=reader:/var/lib/megb-index/regtest/.cookie \
  /usr/bin/python3 -IB /opt/meglabit/explorer/restore_index.py check "$sha"
