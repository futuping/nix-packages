"""Update the stable Codex source pin after building and testing the candidate."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.request import Request, urlopen

from scripts.network import with_network_retries

API = "https://api.github.com/repos/openai/codex"
STABLE_VERSION = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")
SHA256 = r"sha256-[A-Za-z0-9+/]{43}="
FAKE_HASH = "sha256-" + "A" * 43 + "="


def version_key(version: str) -> tuple:
    if not isinstance(version, str) or not STABLE_VERSION.fullmatch(version):
        raise ValueError(f"unexpected stable Codex version: {version!r}")
    return tuple(map(int, version.split(".")))


def github(endpoint: str, accept: str) -> bytes:
    request = Request(API + endpoint, headers={
        "Accept": accept,
        "User-Agent": "futuping-nix-packages",
    })
    if token := os.environ.get("GITHUB_TOKEN"):
        request.add_unredirected_header("Authorization", f"Bearer {token}")

    def read() -> bytes:
        with urlopen(request, timeout=45) as response:
            return response.read()

    return with_network_retries(read, f"fetch {endpoint}")


def latest_stable() -> tuple[str, str]:
    release = json.loads(github("/releases/latest", "application/vnd.github+json"))
    tag = release["tag_name"]
    if (release["draft"] is not False or release["prerelease"] is not False
            or not isinstance(tag, str) or not tag.startswith("rust-v")):
        raise ValueError(f"unexpected Codex release: {tag!r}")
    version = tag[len("rust-v"):]
    version_key(version)
    # The commits endpoint peels annotated tags as well as lightweight tags.
    rev = github(f"/commits/{tag}", "application/vnd.github.sha").decode().strip()
    if not re.fullmatch(r"[0-9a-f]{40}", rev):
        raise ValueError(f"invalid commit SHA for {tag}")
    return version, rev


def v8_metadata(source: Path) -> dict:
    lockfile = (source / "codex-rs/Cargo.lock").read_text()
    versions = re.findall(r'^name = "v8"\nversion = "([^"]+)"$', lockfile, re.MULTILINE)
    if len(versions) != 1 or not STABLE_VERSION.fullmatch(versions[0]):
        raise ValueError("expected one pinned v8 crate in Codex Cargo.lock")
    version = versions[0]
    manifest = source / "third_party/v8" / f"rusty_v8_{version.replace('.', '_')}.sha256"
    checksums = manifest.read_text()
    result = {"version": version}
    for key, artifact in {
        "archiveHash": "librusty_v8_ptrcomp_sandbox_release_aarch64-apple-darwin.a.gz",
        "bindingHash": "src_binding_ptrcomp_sandbox_release_aarch64-apple-darwin.rs",
    }.items():
        matches = re.findall(r"^([0-9a-f]{64})[ \t]+"
                             + re.escape(artifact) + r"$", checksums, re.MULTILINE)
        if len(matches) != 1:
            raise ValueError(f"expected one SHA-256 for {artifact} in {manifest.name}")
        result[key] = matches[0]
    return result


def build_environment() -> dict:
    return {key: value for key, value in os.environ.items()
            if key not in {"GITHUB_TOKEN", "GH_TOKEN"}}


def refresh_build_lock(nix: str, repo: Path, lock: Path, original: bytes) -> None:
    lock = lock.resolve()
    lock.write_bytes(original)
    subprocess.run([nix, "flake", "update", "codex-build-nixpkgs",
                    "--reference-lock-file", str(lock), "--output-lock-file", str(lock)],
                   cwd=repo, env=build_environment(), check=True)
    # Nix may deduplicate or rename nodes when an input reaches the same
    # revision as another input. Compare the graph with only this edge removed.
    def remaining_graph(data):
        graph = json.loads(data)
        nodes = graph["nodes"]
        inputs = nodes[graph["root"]]["inputs"]
        build_id = inputs.pop("codex-build-nixpkgs")
        reachable = set()

        def walk(node):
            if node in reachable:
                return
            reachable.add(node)
            for edge in nodes[node].get("inputs", {}).values():
                if isinstance(edge, str):
                    walk(edge)
        walk(graph["root"])
        if build_id not in reachable:
            del nodes[build_id]
        return graph
    if remaining_graph(original) != remaining_graph(lock.read_bytes()):
        raise ValueError("refresh of Codex build toolchain changed unrelated flake inputs")


def candidate_drv(nix: str, repo: Path, lock: Path, source: dict, attribute: str) -> str:
    # The updater evaluates the proposed override in memory. Other processes
    # reading this checkout only ever see the previous or the validated pin.
    expr = (
        'p: let source = builtins.fromJSON (builtins.getEnv "CODEX_RELEASE_METADATA"); '
        f'in (p.override {{ inherit source; }}).{attribute}.drvPath'
    )
    return subprocess.check_output([
        nix, "eval", "--impure", "--no-update-lock-file", "--raw",
        "--reference-lock-file", str(lock.resolve()), ".#codex", "--apply", expr,
    ], cwd=repo, env={**build_environment(), "CODEX_RELEASE_METADATA": json.dumps(source)},
        text=True).strip()


def reported_cargo_hash(drv: str, stderr: str) -> str:
    # A Git fetch, compilation failure, or hash mismatch from a dependency is
    # not a successful hash probe. Only consume the exact vendor staging FOD.
    pattern = (r"hash mismatch in fixed-output derivation '" + re.escape(drv)
               + r"':\s+specified:\s*" + re.escape(FAKE_HASH)
               + r"\s+got:\s*(" + SHA256 + r")(?=\s|$)")
    match = re.search(pattern, stderr)
    if not match:
        raise RuntimeError(f"failed to compute Codex Cargo vendor hash:\n{stderr.strip()}")
    return match[1]


def build_candidate(nix: str, repo: Path, lock: Path, version: str, rev: str) -> dict:
    print(f"Fetching and validating Codex {version} ({rev})", flush=True)
    # --unpack hashes the source tree using the same NAR representation as
    # fetchFromGitHub. V8's checksums are read from that exact tree.
    prefetch = json.loads(subprocess.check_output([
        nix, "store", "prefetch-file", "--unpack", "--json", "--name", "source",
        f"https://github.com/openai/codex/archive/{rev}.tar.gz",
    ], text=True, env=build_environment()))
    source = {"version": version, "rev": rev, "srcHash": prefetch["hash"],
              "cargoHash": FAKE_HASH, "v8": v8_metadata(Path(prefetch["storePath"]))}
    if not re.fullmatch(SHA256, source["srcHash"]):
        raise ValueError("missing Nix source SHA-256")
    vendor = candidate_drv(nix, repo, lock, source, "cargoDeps.vendorStaging")
    print(f"Computing Cargo dependency hash for {vendor}", flush=True)
    probe = subprocess.run([nix, "build", "--no-link", vendor + "^out"],
                           stderr=subprocess.PIPE, text=True, env=build_environment())
    if not probe.returncode:
        raise RuntimeError("unexpected successful build with placeholder Cargo hash")
    source["cargoHash"] = reported_cargo_hash(vendor, probe.stderr)
    runtime = candidate_drv(nix, repo, lock, source, "tests.stable-runtime")
    subprocess.run([nix, "build", "--no-link", runtime + "^out"], check=True, env=build_environment())
    return source


def atomic_write(path: Path, payload: bytes) -> None:
    with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent, delete=False) as temporary:
        tmp_path = Path(temporary.name)
        try:
            temporary.write(payload)
            temporary.flush()
            os.fchmod(temporary.fileno(), path.stat().st_mode & 0o777)
            os.replace(tmp_path, path)
        finally:
            tmp_path.unlink(missing_ok=True)


def update(path: Path) -> None:
    path = path.resolve(strict=True)
    repo = path.parent.parent
    lock_path = repo / "flake.lock"
    original = path.read_bytes()
    current = json.loads(original)
    version, rev = latest_stable()
    if version_key(version) < version_key(current["version"]):
        raise ValueError(f"latest stable {version} is older than the configured {current['version']}")
    if version == current["version"]:
        if rev != current["rev"]:
            raise ValueError(f"release tag rust-v{version} moved to {rev}; review required")
        print(f"Codex {version} is current")
        return
    original_lock = lock_path.read_bytes()
    nix = os.environ.get("NIX_PACKAGES_NIX", "nix")
    with tempfile.TemporaryDirectory(prefix="codex-build-lock-") as temporary:
        pending_lock = Path(temporary) / "flake.lock"
        refresh_build_lock(nix, repo, pending_lock, original_lock)
        candidate = build_candidate(nix, repo, pending_lock, version, rev)
        validated_lock = pending_lock.read_bytes()
    # CI publishes both files in one commit. Locally, serialize competing
    # Codex publishers and retain any edits made while the build was running.
    directory = os.open(repo, os.O_RDONLY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        if path.read_bytes() != original or lock_path.read_bytes() != original_lock:
            raise RuntimeError("Codex metadata or lock changed while validating; retry")
        payload = (json.dumps(candidate, indent=2) + "\n").encode()
        if validated_lock != original_lock:
            atomic_write(lock_path, validated_lock)
        try:
            atomic_write(path, payload)
        except BaseException:
            if validated_lock != original_lock:
                atomic_write(lock_path, original_lock)
            raise
    finally:
        os.close(directory)
    print(f"Updated Codex {current['version']} -> {version}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True,
                        help="path to packages/codex-source.json in the checkout")
    arguments = parser.parse_args()
    try:
        update(arguments.source)
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.CalledProcessError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
