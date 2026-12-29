#!/bin/bash
# Local unsigned artifacts only. Never includes state, proofs, wallets or credentials.
set -euo pipefail
here=$(realpath "$(dirname "$0")")
root=$(git rev-parse --show-toplevel)
cd "$root"
out=$(realpath -m "${1:?output directory required}")
build=build
kinds=(seed dev)
if (( $# != 1 )); then
  [[ $# == 3 && $2 == --seed-build ]]
  tree=$(realpath "$3")
  cd "$tree/source"
  build="$tree/build"
  kinds=(seed)
  cmp "$tree/SOURCE" <(git rev-parse HEAD)
  (cd "$tree" && sha256sum -c binaries.sha256)
fi
test -z "$(git status --porcelain)"
mkdir -p "$out"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
archives=()
for kind in "${kinds[@]}"; do
  build_dir="$build/megb-$kind"
  if (( $# == 3 )); then build_dir="$build"; fi
  source_dir="$build_dir/src"
  wallet=ON
  if [[ $kind == seed ]]; then wallet=OFF; fi
  grep -qx "BUILD_BITCOIN_WALLET:BOOL=$wallet" "$build_dir/CMakeCache.txt"
  name=meglabit-regtest-$kind
  dest=$tmp/$name
  mkdir -p "$dest"
  install -m755 "$source_dir"/{meglabitd,meglabit-cli} "$dest/"
  install -m644 COPYING doc/meglabit/{chain-spec,staging}.md "$dest/"
  git rev-parse HEAD >"$dest/SOURCE"
  printf 'LOCAL REGTEST ONLY. Unsigned development build. No production funds.\n' >"$dest/README"
  if [[ $kind == seed ]]; then
    install -m644 contrib/meglabit/staging/{megb-local.service,health.py} "$dest/"
  fi
  strip --strip-debug "$dest"/{meglabitd,meglabit-cli}
  python3 contrib/devtools/security-check.py "$dest"/{meglabitd,meglabit-cli}
  (cd "$dest"; sha256sum * > "$tmp/checksums"; mv "$tmp/checksums" SHA256SUMS; sha256sum -c SHA256SUMS)
  tar --sort=name --owner=0 --group=0 --numeric-owner --mtime=@0 --mode=u+rwX,go+rX,go-w -C "$tmp" -cf - "$name" |
    gzip -n >"$tmp/$name.tar.gz"
  python3 -IB "$here/check_revision.py" --checkout "$tmp/$name.tar.gz"
  archives+=("$name.tar.gz")
done
(cd "$tmp" && sha256sum "${archives[@]}" > SHA256SUMS)
for archive in "${archives[@]}" SHA256SUMS; do
  mv -fT "$tmp/$archive" "$out/$archive"
done
