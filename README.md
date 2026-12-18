# nix-packages

Additional Nix packages and early stable releases for Apple Silicon.

Add the flake input and follow the consumer's nixpkgs revision:

```nix
inputs.nix-packages = {
  url = "github:futuping/nix-packages";
  inputs.nixpkgs.follows = "nixpkgs";
};
```

Register this package source once in the nix-darwin module list:

```nix
modules = [
  inputs.nix-packages.darwinModules.default
];
```

After that, add or remove only bare application names in the package list.
The shared module makes every package available without selecting any of them.
It also registers lifecycle management for applications that need it; ToDesk
automatically follows its presence in `environment.systemPackages`. There are
no per-application local imports, implementation files, or required enable
options. Keep the shared source module imported when removing an application so
its owned installation can be cleaned up during the next activation. Focused
`darwinModules.<name>` exports remain available for existing consumers.
When ToDesk has never been selected, the shared module creates no ToDesk state
directories and does not touch an unmanaged installation.

## Codex CLI

Select `codex` in `environment.systemPackages`. The default Darwin module
compares the consumer's `pkgs.codex.version` with the last validated OpenAI
stable release in this repository. It uses the source build while that release
is newer. At equal or higher versions it selects the consumer's nixpkgs
derivation, including any packaging fixes from that revision.

The daily updater reads the latest [OpenAI Codex release](https://github.com/openai/codex/releases/latest),
resolves its stable Rust tag to a commit, and pins the source, vendored Cargo
dependencies and Apple Silicon V8 inputs. For each new release it refreshes
the dedicated `codex-build-nixpkgs` input, which supplies the Rust toolchain,
Codex recipe and app-server resources. CI commits this lock update and the
release metadata together after building and checking the candidate on Apple
Silicon. If a release needs packaging changes, consumers keep the last
published build.

Validated Apple Silicon releases use the [utitsoga binary cache](#binary-cache).
The updater publishes the Codex package and its runtime dependencies after
the package and app-server checks pass. It then downloads the signed closure
into an empty store with builders disabled before committing the release
metadata and lock. Pull requests have read-only access. A trusted main-branch
run of `Check Codex CLI` also checks substitution on a fresh Linux runner.

To refill an evicted entry, run `Check Codex CLI` on `main`. For an older
release, supply the full SHA of its published main-branch commit as
`pin_commit`. The job restores just the release metadata and lock in its
temporary checkout. It uses the current publisher and does not change main.
Consumers need the cache settings below and an exact matching store path.

To run the updater and check a candidate in a writable checkout:

```sh
nix run --no-update-lock-file .#update-codex
nix run --no-update-lock-file .#codex-package-check
```

Refresh the consumer's `nix-packages` input and activate the system to use the
published release. Updating the consumer's `nixpkgs` input also reevaluates
which package supplies `codex`.

## ego lite

`ego-lite` packages the official Apple Silicon DMG and exposes the bundled
`ego-browser` executable on `PATH`. The derivation disables fixups so the
notarized Developer ID signature from CITRO LABS PTE. LIMITED remains intact.
The browser binary is closed source and is therefore marked unfree; the upstream
repository's MIT license covers the open-source automation harness rather than
the browser itself.

Select its bare package name:

```nix
environment.systemPackages = with pkgs; [
  ego-lite
];
```

## ShardX Launcher

`shardx-launcher` packages the official Apple Silicon launcher DMG. Upstream
renamed ShardX Launcher to ShardBrowser Launcher in 2.1.0, including the DMG,
app bundle, and executable names. The package and updater accept the exact
names for each version and retain the public `shardx-launcher` attribute.
The launcher is MIT licensed, but its first run downloads a separate,
closed-source Chromium engine and fingerprint library from ProxyShard's CDN.
Older ShardX releases did not carry an Apple Developer ID signature. The
verified 2.1.1 release is Developer ID signed; the derivation preserves the
upstream bundle and signature without re-signing.

Select its bare package name:

```nix
environment.systemPackages = with pkgs; [
  shardx-launcher
];
```

Run `nix run --no-update-lock-file .#shardx-launcher-package-check` to build
and inspect the installed bundle's name, ID, version, executable, and arm64
architecture without launching it, plus strict signature verification for
renamed releases. Push/PR CI runs this native check, and the
daily updater runs it before publishing a changed launcher source.

## WordCraft CLI

`wordcraft-cli` packages the official macOS universal command-line release,
separately from the WordCraft desktop application's Homebrew Cask. It provides
document conversion, inspection, scripted editing, and a headless MCP server.
The package preserves the upstream executable and its code signature by
disabling fixups.

Select the bare `wordcraft-cli` attribute in
`environment.systemPackages = with pkgs; [ ... ];`.
The package is currently exported for `aarch64-darwin`.

For a headless Codex connection after installation:

```sh
codex mcp add wordcraft -- wordcraft-cli mcp --author Codex
```

The author name labels edits; tracking must be enabled explicitly per document
with `review.trackChanges` and `{"value": true}`. The server runs over stdio
without opening the desktop app. Optional `--automation-read-root` and
`--automation-write-root` arguments restrict it to existing document folders.

From a writable checkout:

```sh
nix run --no-update-lock-file .#update-wordcraft-cli -- --check
nix run --no-update-lock-file .#wordcraft-cli-package-check
```

The updater accepts stable release tags, matches the exact universal CLI ZIP,
checks bounded downloads from reviewed HTTPS hosts and GitHub asset digests,
and rejects downgrades or same-version content changes. The package check
verifies the preserved signature and architectures, then exercises MCP
initialization, document editing, tracked-change authorship, DOCX saving, and
page rendering in an isolated temporary directory. CI runs this native check
on Apple silicon. The existing daily updater also checks the CLI; consumers
still update their own lock and activate their system explicitly.

The archive validator accepts the reviewed top-level executable and legal
documents, including the `ATTRIBUTION.md` and `NOTICE` added in 0.12.0.
Both are retained under `share/doc/wordcraft-cli`. Unknown files, nested paths,
symlinks, duplicate entries, and invalid signatures still fail validation.

## ToDesk

`todesk` selects the signed macOS universal payload from the official PKG.
Its download requires interactive browser verification, so the package uses
`requireFile` with a reviewed SHA-256. The proprietary installer is not stored
in this repository or uploaded to a public binary cache. For the pinned release:

1. Download the PKG linked in `packages/todesk-source.json` using a browser.
2. Import it: `nix-store --add-fixed sha256 /path/to/ToDesk_5.3.1.0.pkg`.
3. Run `nix run --no-update-lock-file .#todesk-package-check` to build and verify
   the packaged app, component signatures, architecture, and service contracts.

ToDesk needs a writable app at `/Applications/ToDesk.app`, a system service,
a session agent, and its upstream setuid XPC helper. The shared source module
handles this remotely; select only the bare package name:

```nix
environment.systemPackages = with pkgs; [
  todesk
];
```

The module automatically enables management when `todesk` is selected. The
selection package retains the payload without exposing another immutable app
in Finder; its `todeskPayload` attribute provides the original signed files.
The module owns the deployed app, AI payload, audio driver and launchd plists;
it refuses to overwrite an existing unmanaged installation. It stages updates
before replacement, rolls back failed deployment, and preserves runtime data
when disabled. Remove `todesk` from the package list and keep the shared source
module imported so the next activation cleans up its installation. Explicit
`programs.todesk.enable` and `programs.todesk.package` overrides remain available
for advanced configurations; `package` accepts either a selection package or a
raw payload. It does not execute vendor installer/telemetry scripts or install
the vendor's competing uninstaller/watch services. The UI does not auto-start
unless `programs.todesk.uiAutoStart` is enabled. Screen Recording and
Accessibility approvals remain in macOS System Settings. Audio driver changes
may require logging out or restarting; activation does not kill audio services.
The upstream-required writable directories add resources outside the app's
original seal. The module verifies the clean staged signature first, then
compares deployed code and resources against the pinned payload while excluding
only those runtime directories. It never re-signs the app. Quit the ToDesk UI
before upgrading or disabling it; an unchanged deployment remains usable.

ToDesk is frozen at `5.3.1.0`. Its scheduled release monitor and GitHub
Actions checks are paused. Maintainers can still query the official metadata
and manually verify an imported installer from a local checkout:

```sh
nix run --no-update-lock-file .#update-todesk -- --report
nix run --no-update-lock-file .#update-todesk -- --check
nix run --no-update-lock-file .#update-todesk -- --artifact /absolute/path/ToDesk_VERSION.pkg
nix-store --add-fixed sha256 /absolute/path/ToDesk_VERSION.pkg
nix run --no-update-lock-file .#todesk-package-check
```

`--report` queries metadata only and succeeds when a valid newer release is
pending. It cannot be combined with `--check` or `--artifact`. `--check`
retains its exit status of 1 for a pending update, for callers that explicitly
want that signal. Neither metadata-only mode changes the reviewed source pin
or verifies the installer hash.

The importer verifies the installer and app identities, notarization, version,
architectures, and SHA-256 before changing the source pin. It ignores gray
rollouts and rejects downgrades and same-version mutations. The full local
check suite covers the package, overlay, lifecycle module and metadata.
Native payload verification requires the manually imported PKG and must be
run by the maintainer before publishing a new pin. These checks do not establish
that an interactive remote-control session or macOS privacy approvals work.

## Neomacs

`neomacs` forwards the upstream Apple Silicon Nix package at revision
`ac55a92a45fb2c93a98b27d72fffb02b057f9fe5`, retaining the upstream flake's
locked build dependencies. The input URL pins the revision so a lock refresh
keeps this version. Its automatic updates and GitHub Actions checks are paused.
The package keeps the upstream `neomacs` command and adds
`Applications/Neomacs.app` for Finder and Dock launching. The app contains the
[VSCodeEmacs icon](https://github.com/VSCodeEmacs/Emacs/blob/8df69304a75d4a1a86894c6529331da406157333/images/icon.png),
pinned by revision and hash and converted to a 512x512 ICNS representation,
and a small native launcher that starts the dependency-tracked
upstream CLI wrapper. It is a Nix application entry point, not a self-contained
redistributable DMG. Nix-darwin exposes it through `/Applications/Nix Apps`.
The bundle includes an icon source notice; changing the icon does not rebuild
the upstream Neomacs core.

For Finder's **Open With** menu, the bundle declares text and source files as
editable, with explicit extensions including `.md`, `.nix`, `.org`, `.el`,
`.json`, `.yaml`, `.toml`, and common programming languages. The extension
inventory follows [GNU Emacs' macOS declaration](https://github.com/emacs-mirror/emacs/blob/master/nextstep/templates/Info.plist.in)
and adds common modern text formats. It is not an exhaustive list of files
Emacs can read, nor a promise that every language mode, grammar or language
server is bundled. File association and syntax-aware editing are separate.

All entries use `LSHandlerRank = Alternate`; the package does not set or reset
the user's default applications. macOS can still choose an alternate handler
when a file has no preferred handler; this is not an absolute opt-out from its
automatic selection. A generic `public.data` Viewer fallback
permits unknown or extensionless flat files without claiming folders or app
bundles. Only system-defined UTIs are referenced; no format ownership or
private UTI is declared. Explicit extension associations stay separate from
the generic `public.text` entry because
[Apple's document-type rules](https://developer.apple.com/library/archive/documentation/General/Reference/InfoPlistKeyReference/Articles/CoreFoundationKeys.html)
make `LSItemContentTypes` override extensions in the same dictionary.

The launcher receives Finder's file-open Apple events, including subsequent
opens while it is already running. Each Finder batch starts a separate Neomacs
session with literal file arguments; it does not inject Lisp, enable a server,
or change the user's initialization. The event receiver has no separate Dock
icon and normally exits after its last session ends. Reopening the app
activates the latest session. Direct command-line arguments still execute the
upstream CLI unchanged. This bridge is necessary because the pinned upstream
winit application delegate does not handle Finder open-document events; it
does not promise buffer reuse in an already-running Neomacs session.
Explicitly quitting or force-quitting the receiver does not kill editing
sessions or discard their unsaved buffers; a later Finder open starts a new
receiver.

The bundle's display name is `Neomacs`, but the pinned upstream GUI runs as a
separate `.neomacs-wrapped` process. Upstream's winit menu uses that process's
name, which can also appear in the macOS menu bar. Changing the launcher's
bundle metadata does not rename this child process. This package leaves the
upstream process and its invocation/resource paths unchanged.

The launcher is built separately from Neomacs: adding or changing the entry
point reuses an unchanged upstream build. A new upstream Store path generates
a matching launcher automatically, so no host paths or PATH lookups are baked
into the source. Only the new launcher bundle is ad-hoc signed; the upstream
program and its runtime resources are not modified or re-signed. Nix reuses
matching outputs or binary caches when available; otherwise it compiles the
upstream source and its missing dependencies.

The launcher also uses upstream's pinned nixpkgs, and the overlay forwards the
exact same derivation built by CI. Following a consumer's separate nixpkgs pin
therefore does not change Neomacs's compiler inputs or invalidate its cache.

To move the pin intentionally, first choose a revision in `flake.nix`. From a
writable checkout, refresh only that input and check the candidate on Apple
Silicon:

```sh
nix flake lock
nix run --no-update-lock-file .#neomacs-package-check
```

The check exercises `--version`, the embedded fingerprint, and its matching
runtime image through both the CLI and app launcher, and verifies the app's
metadata, icon and signature. It does not start the GUI or load user
configuration, and is not a full interactive application test. The
`checks.aarch64-darwin.neomacs-launcher` fixture additionally verifies argument
forwarding and automatic retargeting when the upstream package path changes,
and tests the production Apple-event delegate without a GUI or real Neomacs.

For an opt-in LaunchServices integration test in a logged-in macOS session,
run from a writable checkout outside system temporary directories:

```sh
nix run --no-update-lock-file .#neomacs-finder-check
```

This uses a uniquely identified temporary app and a fake Neomacs process. It
checks cold and warm file opens, multi-file arguments, spaces and Unicode,
`.nix`/`.md` Open With candidates, ordinary app launching, and receiver shutdown.
The fixture uses a unique child directory in the current workspace; set
`NEOMACS_FINDER_TEST_ROOT` to choose another writable workspace. macOS may
exclude apps staged under system temporary directories from candidate
discovery even when registration reports success. The test temporarily
registers only that fixture with LaunchServices, unregisters it on completion,
removes its files, and never sets
default file handlers. It does not test Neomacs rendering, window focus, or its
language modes. No GUI test is run by the headless package check.

Select the package by its bare name:

```nix
environment.systemPackages = with pkgs; [
  neomacs
];
```

### Binary cache

Validated Apple Silicon Codex and Neomacs builds share the public `utitsoga`
Cachix cache. Consumers can add it without installing Cachix or changing the
bare package selection:

```nix
nix.settings = {
  extra-substituters = [ "https://utitsoga.cachix.org" ];
  extra-trusted-public-keys = [
    "utitsoga.cachix.org-1:vEIve6o6RwvjUotznYxEDqQmBPV8SWaOupBsA2GAq4k="
  ];
};
```

Determinate Nix users should put the equivalent two assignments in
`/etc/nix/nix.custom.conf`, which its managed `nix.conf` includes. Keep
signature verification enabled. The cache is additive to the configured
upstream caches and does not replace `cache.nixos.org`.

When enabled, Neomacs CI publishes only after the native launcher, package,
signature, smoke, and standalone-lock checks pass. It selects the final package
and Crane's small
import-from-derivation source as cache roots, without scanning the whole Store.
Cachix follows all transitive references from those roots. A fresh Linux runner
then disables every local and remote builder and proves that the complete
Darwin package can be substituted. If any output is missing or has different
locked inputs, Nix fails that check instead of building it. Cache eviction or
an input change can still cause a future local build until CI has published
the exact new Store paths.

The currently locked upstream pdump images retain build-environment references,
including Cargo, Clang and dependency artifacts. These are therefore part of
the upstream output's closure and are followed by the cache publisher, even
though they are not selected as separate cache roots. Caching avoids local
compilation; it does not by itself minimize that closure. This package preserves
the upstream executables and runtime images; removing those references requires
a separately validated upstream or runtime-packaging change.

Cachix stores new Store paths alongside existing ones; pushing an already
cached path [does not overwrite it](https://docs.cachix.org/faq#does-pushing-a-store-path-override-an-existing-entry).
An icon-only update adds a small app output while reusing the same core path.
The cache's 5 GB allowance counts compressed stored data, not the uncompressed
local closure, and Cachix normally excludes paths already available from
`cache.nixos.org`. At capacity, its
[garbage collector](https://docs.cachix.org/garbage-collection) evicts unpinned
paths by last access time; it does not implement "replace the previous app
version" semantics. This workflow neither creates pins nor deletes cached
paths. If explicit latest-version retention is added later, bound the pin's
[revision count](https://docs.cachix.org/pins#controlling-retention-with-pins):
pin revisions otherwise accumulate indefinitely. Verify the new cache upload
before changing retention, and remember that eviction can make old consumer
locks require rebuilding.

## Automatic updates

The `Update packages` workflow checks the three binary packages and the Codex
source release daily at 00:17 UTC (08:17 Beijing time) and supports manual
dispatch. This timing leaves room for Codex CLI releases that follow
overnight model announcements. These updaters
share one Apple Silicon runner to reduce hosted runner allocation failures.
Each starts from a fresh checkout of the latest `main`, with its own native
validation and source metadata commit. A rejected candidate
cannot contaminate the next checkout or block the other packages' validated
updates. Publication runs only on `main`; a final result check still fails the
job if any package failed. A lost runner can still interrupt the remaining
updates; sharing a runner does not guarantee hosted capacity.

A separate Linux workflow retries this updater at most twice when every failed
job is a native job that never acquired a runner and GitHub explicitly reports
macOS ARM capacity constraints. It verifies the repository, workflow, branch,
event, attempt, job states and annotations before requesting a retry, and
rechecks the run immediately before submitting. Only scheduled and manually
dispatched updates on `main` qualify; three total attempts exhaust the budget.
Any actual package failure, ToDesk monitoring error, unknown job or mixed
failure prevents automatic retry. The two paused jobs may appear as skipped in
the complete job list. GitHub may also rerun successful dependent
jobs when retrying a failed prerequisite. Native validation and publication
gates remain required, and persistent capacity failures remain visible.

Inspect the decision without requesting a rerun:

```sh
GITHUB_TOKEN="$(gh auth token)" nix run --no-update-lock-file .#retry-update-ci -- \
  --repository futuping/nix-packages --run-id RUN_ID --attempt ATTEMPT
```

Only `--apply` submits the retry. The helper executes trusted `main` and never
runs artifacts or source from the triggering checkout.

Push/PR validation likewise shares one Apple Silicon runner for the three
active binary package checks.

Network requests retry transient server errors, rate limits, timeouts, and
interrupted connections at most three times. Each download attempt starts
from scratch and recomputes its hash. Permanent HTTP errors, certificate
failures, invalid release metadata, hash mismatches, and signature failures
are not retried or suppressed.

ShardX Launcher requires one exact Apple Silicon release asset, downloads it
from an allowlisted GitHub host, and verifies its SHA-256 against GitHub's asset
digest when available. Upstream sometimes publishes a release before uploading
its assets. If a newer stable release is less than six hours old and its Apple
Silicon asset is absent, the updater logs a warning, preserves the existing
source, and tries again on the next daily run. Missing assets after that window,
invalid publication timestamps, removed current assets, duplicate assets, and
invalid URLs or digests still fail validation.

ego lite follows the public website's canonical Apple Silicon CDN URL instead
of versioned release assets. Referral-channel URLs can retain older installers
and are not used as the release source.
Its updater cross-checks the downloaded SHA-256 against the CDN's S3 metadata,
records the S3 version ID, mounts the DMG on macOS, and validates the bundle
version, bundle ID, Developer ID authority, Team ID, executable architecture,
strict code signature, and bundled CLI. Validation copies the bundle without
HFS resource forks and Finder metadata, matching the data files installed by
`undmg`; it never re-signs the application or skips signature verification.
Any changed artifact under an unchanged application version also fails for
manual review. A new S3 object version containing the exact same bytes and
application metadata is a no-op; the existing source and provenance are kept.
The updater imports the verified DMG into the Nix Store at the same fixed
output path used by the package. It checks that path before changing the source
pin. The package build can then reuse the exact verified file if the CDN changes
between the update and the build. The final bundle must still pass
`.#ego-lite-package-check` for Developer ID signature and notarization.

Push and pull request CI run `.#ego-lite-ci-check` in a temporary checkout of
the tested commit. If the CDN has a newer verified release, this check reports
that it built the newer candidate, and the committed pin stays untouched. The
scheduled updater publishes changes only after the native package check passes.
Unexpected bytes for the same application version and failed validations still
fail both workflows.

The S3 version ID records provenance. The public CDN does not expose a reliable
download URL for historical DMGs, so an older pin can still fail on a clean
machine if its exact DMG is missing from the Nix Store and the CDN has replaced
it. CI does not publish copies of the proprietary installer.

The paused Neomacs update job retains its native build, smoke test and
standalone flake gates. When enabled, it uploads the validated candidate to the
binary cache before committing `flake.lock`. Resuming automatic updates also
requires explicitly changing the input to follow a branch.

GitHub disables scheduled workflows in inactive public repositories after 60
days. When no package update has occurred for 30 days, the workflow creates an
empty heartbeat commit so the schedule remains active without changing package
contents.

## Maintainer environment

The flake pins the maintainer toolchain, including Python 3.14 and the Nix CLI
used for Neomacs lock updates and standalone evaluation. The maintainer check
parses workflow YAML with pinned `yq` and validates GitHub Actions expressions,
job dependencies, matrix usage, and event schemas with pinned `actionlint`
before running tests.
Enter it from the repository root with:

```sh
nix develop --no-update-lock-file .#maintainer
```

Run every offline updater test through the same locked Python, without using a
host `python3` or user-installed Python packages:

```sh
nix run --no-update-lock-file .#maintainer-check
```

After native package validation, maintainers can publish the selected checkout
with `nix run --no-update-lock-file .#push-codex-cache` or
`nix run --no-update-lock-file .#push-neomacs-cache`. These apps use the
repository's locked Nix and Cachix executables. Set `CACHIX_AUTH_TOKEN` only in
the publishing process environment; never put a token in the flake, source
files, URLs, or command arguments. CI obtains it from the repository's
`CACHIX_AUTH_TOKEN` Actions Secret only for successful publication on `main`.
Pull requests cannot publish. When the Neomacs update job is enabled, it
caches the candidate before committing its lock.

CI runs the active offline tests on Python 3.9 and 3.14. The scheduled workflow
uses the locked Nix entry points, and push and pull request CI runs the three
active native package checks on Apple Silicon. The ToDesk and Neomacs offline
tests remain available through the full local `.#maintainer-check` suite.
The paused jobs require the repository variables `TODESK_CI_ENABLED` or
`NEOMACS_CI_ENABLED`, respectively, to be set to `true`. To restore full
automated coverage, restore the app's offline tests and evaluation probes in
`Check flake` as well.

On Apple silicon macOS, run an updater manually from the repository root with:

```sh
nix run --no-update-lock-file .#update-ego-lite
nix run --no-update-lock-file .#update-shardx-launcher
```

Consumers receive published updates the next time they update the
`nix-packages` flake input.
