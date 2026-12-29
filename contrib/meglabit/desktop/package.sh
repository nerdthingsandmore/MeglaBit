#!/bin/bash
set -euo pipefail
here=$(realpath "$(dirname "$0")")
cd "$(git rev-parse --show-toplevel)"
if [ -n "$(git status --porcelain)" ]; then
    echo 'Record source changes before packaging' >&2
    exit 1
fi
out=$(realpath -m "${1:?Specify output directory}")
mkdir -p "$out"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
name=meglabit-qt-regtest-linux-x86_64
dest="$tmp/$name"
mkdir "$dest"
install -m755 build/megb-dev/src/qt/meglabit-qt build/megb-dev/src/{meglabit-cli,meglabitd} contrib/meglabit/desktop/start-regtest "$dest/"
install -m644 COPYING "$dest/"
install -m644 doc/meglabit/desktop.md "$dest/README.md"
for notice in src/leveldb/LICENSE src/univalue/COPYING src/secp256k1/COPYING src/crypto/ctaes/COPYING; do
    printf '\n%s\n\n' "$notice"
    cat "$notice"
done >"$dest/NOTICES.txt"
git rev-parse HEAD >"$dest/SOURCE"
strip --strip-debug "$dest"/meglabit{d,-cli,-qt}
python3 contrib/devtools/security-check.py "$dest"/meglabit{d,-cli,-qt}
for file in "$dest"/meglabit{d,-cli,-qt}; do
    ldd "$file" >"$tmp/libs"
    if grep 'not found' "$tmp/libs"; then exit 1; fi
    awk '/=> \// { print $3 }' "$tmp/libs" >>"$tmp/paths"
done
while read -r library; do
    dpkg-query -S "$(realpath "$library")" 2>/dev/null || dpkg-query -S "$library"
done < <(sort -u "$tmp/paths") | cut -d: -f1 |sort -u > "$tmp/packages"
xargs -r dpkg-query -W < "$tmp/packages" > "$dest/RUNTIME.txt"
(cd "$dest"; sha256sum * > "$tmp/sums"; mv "$tmp/sums" SHA256SUMS; sha256sum -c SHA256SUMS)
tar --sort=name --owner=0 --group=0 --numeric-owner --mtime=@0 --mode=u+rwX,go+rX,go-w -C "$tmp" -cf - "$name" |
    gzip -n >"$tmp/$name.tar.gz"
python3 -IB "$here/../staging/check_revision.py" --checkout "$tmp/$name.tar.gz"
(cd "$tmp" && sha256sum "$name.tar.gz" > "$name.tar.gz.sha256")
mv -fT "$tmp/$name.tar.gz" "$out/$name.tar.gz"
mv -fT "$tmp/$name.tar.gz.sha256" "$out/$name.tar.gz.sha256"
