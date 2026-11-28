#!/usr/bin/env bash
set -euo pipefail

temporary=$(mktemp -d "${TMPDIR:-/tmp}/ego-lite-ci.XXXXXX")
trap 'rm -rf -- "$temporary"' EXIT
checkout="$temporary/checkout"
mkdir -- "$checkout"
checkout=$(cd -- "$checkout" && pwd -P)

# Export tracked files so Nix does not need Git history in a shallow checkout.
root=$(git rev-parse --show-toplevel)
git -C "$root" archive --format=tar HEAD | tar -xf - -C "$checkout"
source="$checkout/packages/ego-lite-source.json"
original=$(<"$source")

NIX_PACKAGES_REPOSITORY="$checkout" nix run --no-update-lock-file "path:$checkout#update-ego-lite"
if [[ $(<"$source") != "$original" ]]; then
  echo '::warning title=ego lite CDN advanced::Checking a newer signed DMG. The committed source pin is unchanged and was not built by this check.'
fi
nix run --no-update-lock-file "path:$checkout#ego-lite-package-check"
