import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "push_codex_cache.sh"
BASH = os.environ.get("NIX_PACKAGES_BASH", "/bin/bash")
OUTPUT = "/nix/store/" + "a" * 32 + "-codex-0.179.0"


class CodexCacheTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="codex cache ")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.log = self.root / "events"
        self.tool = self.root / "mock tool"
        self.tool.write_text(
            f"#!{sys.executable}\n" + textwrap.dedent(
                """\
                import json, os, sys
                from pathlib import Path

                args = sys.argv[1:]
                token = bool(os.environ.get("CACHIX_AUTH_TOKEN"))
                mode = os.environ["MODE"]
                output = os.environ["OUTPUT"]
                with open(os.environ["LOG"], "a") as events:
                    print(json.dumps([args, token]), file=events)
                if args[0] == "build":
                    if "--print-out-paths" in args:
                        print(output)
                        if mode == "extra-output":
                            print("/nix/store/unrelated")
                    elif mode == "failed-check":
                        sys.exit(41)
                elif args[0] == "push":
                    if mode == "upload-failed":
                        sys.exit(42)
                elif args[0] == "pin":
                    if mode == "pin-failed":
                        sys.exit(45)
                elif "--realise" in args:
                    store = Path(args[args.index("--store") + 1])
                    assert not store.exists()
                    if mode == "cache-miss":
                        sys.exit(43)
                    if mode != "missing-binary":
                        binary = store / output.lstrip("/") / "bin/codex"
                        binary.parent.mkdir(parents=True)
                        binary.touch(mode=0o755)
                else:
                    sys.exit(44)
                """
            )
        )
        self.tool.chmod(0o755)

    def publish(self, mode="success", token="test-token"):
        result = subprocess.run(
            [BASH, str(SCRIPT)],
            cwd=SCRIPT.parents[1],
            env={
                **os.environ,
                "NIX_PACKAGES_NIX": str(self.tool),
                "NIX_PACKAGES_CACHIX": str(self.tool),
                "NIX_PACKAGES_NIX_STORE": str(self.tool),
                "NIX_PACKAGES_REPOSITORY": str(SCRIPT.parents[1]),
                "TMPDIR": str(self.root),
                "LOG": str(self.log),
                "MODE": mode,
                "OUTPUT": OUTPUT,
                "CACHIX_AUTH_TOKEN": token,
            },
            capture_output=True, text=True, timeout=15,
        )
        calls = [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []
        return result, calls

    def test_only_checked_package_is_uploaded_then_downloaded_in_an_empty_store(self):
        result, calls = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([has_token for _, has_token in calls], [False, False, True, False, True])
        checks, package, push, verify, pin = [args for args, _ in calls]
        self.assertIn(".#checks.aarch64-darwin.codex-runtime", checks)
        self.assertIn(".#checks.aarch64-darwin.codex-selection", checks)
        self.assertIn(".#packages.aarch64-darwin.codex", package)
        self.assertEqual(push, ["push", "utitsoga", OUTPUT])
        self.assertEqual(verify[verify.index("--realise") + 1], OUTPUT)
        self.assertEqual(verify[verify.index("--max-jobs") + 1], "0")
        self.assertEqual(verify[verify.index("builders") + 1], "")
        self.assertEqual(verify[verify.index("require-sigs") + 1], "true")
        self.assertEqual(pin, [
            "pin", "utitsoga", "codex-aarch64-darwin", OUTPUT, "--keep-revisions", "1"
        ])
        self.assertFalse(Path(verify[verify.index("--store") + 1]).exists())
        self.assertNotIn("test-token", result.stdout + result.stderr + self.log.read_text())

    def test_failure_blocks_publication(self):
        for mode, count in (
            ("failed-check", 1), ("extra-output", 2), ("upload-failed", 3),
            ("cache-miss", 4), ("missing-binary", 4), ("pin-failed", 5),
        ):
            with self.subTest(mode=mode):
                self.log.write_text("")
                result, calls = self.publish(mode)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(len(calls), count)
                self.assertNotIn("Pinned codex-aarch64-darwin", result.stdout)

    def test_no_token_fails_before_accessing_store(self):
        result, calls = self.publish(token="")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, [])
