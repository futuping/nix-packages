#!/usr/bin/env bash
set -euo pipefail

if [[ $# -eq 1 && "$1" == --help ]]; then
  echo 'Usage: nix run --no-update-lock-file .#push-codex-cache'
  echo 'Run after .#codex-package-check with CACHIX_AUTH_TOKEN in the environment.'
  exit 0
fi
if [[ $# -ne 0 ]]; then
  echo 'error: only --help is supported' >&2
  exit 2
fi

: "${NIX_PACKAGES_NIX:?run through nix run .#push-codex-cache}"
: "${NIX_PACKAGES_NIX_STORE:?run through nix run .#push-codex-cache}"
: "${NIX_PACKAGES_CACHIX:?run through nix run .#push-codex-cache}"
: "${CACHIX_AUTH_TOKEN:?a Cachix write token is required}"
# Only the two Cachix write commands need the token.
export -n CACHIX_AUTH_TOKEN
cd -- "${NIX_PACKAGES_REPOSITORY:-$PWD}"
if [[ ! -f flake.nix || ! -f flake.lock || ! -f packages/codex-source.json ||
      ! -f packages/codex.nix || ! -f scripts/push_codex_cache.sh ]]; then
  echo 'error: run from the nix-packages checkout to publish' >&2
  exit 2
fi

# Recheck availability for this exact pin with compilation disabled. Only
# publish the package and the runtime references Cachix follows from it.
output="$(
  flags=(--no-link --no-update-lock-file --max-jobs 0 --builders "")
  "$NIX_PACKAGES_NIX" build "${flags[@]}" \
    .#checks.aarch64-darwin.codex-selection .#checks.aarch64-darwin.codex-runtime || exit $?
  "$NIX_PACKAGES_NIX" build "${flags[@]}" --print-out-paths .#packages.aarch64-darwin.codex
)"
if [[ ! "$output" =~ ^/nix/store/[a-z0-9]{32}-codex-[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo 'error: unexpected Codex output path' >&2
  exit 1
fi
CACHIX_AUTH_TOKEN="$CACHIX_AUTH_TOKEN" "$NIX_PACKAGES_CACHIX" push utitsoga "$output"

# Verify the closure before the updater commits its pin. Start with an empty
# store and a fresh narinfo cache to avoid reusing a negative pre-build lookup.
scratch=$(mktemp -d "${TMPDIR:-/tmp}/codex-cache-check.XXXXXXXX")
cleanup() {
  chmod -R u+w -- "$scratch"
  rm -r -- "$scratch"
}
trap cleanup EXIT
scratch=$(cd -- "$scratch" && pwd -P)
XDG_CACHE_HOME="$scratch/cache" "$NIX_PACKAGES_NIX_STORE" \
  --store "$scratch/empty" --max-jobs 0 --option builders "" \
  --option substituters "https://cache.nixos.org https://utitsoga.cachix.org" \
  --option extra-trusted-public-keys "utitsoga.cachix.org-1:vEIve6o6RwvjUotznYxEDqQmBPV8SWaOupBsA2GAq4k=" \
  --option require-sigs true --option narinfo-cache-negative-ttl 0 \
  --realise "$output" --no-gc-warning
test -x "$scratch/empty$output/bin/codex"
printf 'Verified Codex from an empty store: %s\n' "$output"

# Move the single retained revision only after signature-checked substitution.
CACHIX_AUTH_TOKEN="$CACHIX_AUTH_TOKEN" "$NIX_PACKAGES_CACHIX" pin \
  utitsoga codex-aarch64-darwin "$output" --keep-revisions 1
printf 'Pinned codex-aarch64-darwin in utitsoga: %s\n' "$output"
