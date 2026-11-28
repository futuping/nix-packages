#!/usr/bin/env bash
set -euo pipefail

root=$(git rev-parse --show-toplevel)
temporary=$(mktemp -d "${TMPDIR:-/tmp}/ego-lite-ci.XXXXXX")
checkout="$temporary/checkout"
cleanup() {
  cd -- "$root"
  if [[ -f "$checkout/.git" ]]; then
    git worktree remove --force -- "$checkout"
  fi
  rmdir -- "$temporary"
}
trap cleanup EXIT

# Validate the checked commit in an isolated worktree. If the official CDN
# advanced, the updater changes only this candidate and imports its exact DMG.
git -C "$root" worktree add --quiet --detach "$checkout" HEAD
cd -- "$checkout"
NIX_PACKAGES_REPOSITORY="$checkout" nix run --no-update-lock-file .#update-ego-lite
if ! git diff --quiet -- packages/ego-lite-source.json; then
  echo '::warning title=ego lite CDN advanced::Checking a newer signed DMG. The committed source pin is unchanged and was not built by this check.'
fi
nix run --no-update-lock-file .#ego-lite-package-check
