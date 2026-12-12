import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import update_codex as updater


class CodexUpdaterTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.repo = Path(temporary.name)
        self.path = self.repo / "packages/codex-source.json"
        self.path.parent.mkdir()
        self.current = {"version": "0.99.0", "rev": "0" * 40}
        self.path.write_text(json.dumps(self.current))
        self.lock = self.repo / "flake.lock"
        self.lock.write_bytes(b"original lock")
        self.release = self.patch("latest_stable", return_value=("0.100.0", "a" * 40))
        self.refresh = self.patch("refresh_build_lock",
                                  side_effect=lambda nix, repo, lock, original: lock.write_bytes(b"new lock"))
        self.build = self.patch("build_candidate", return_value={"version": "0.100.0", "rev": "a" * 40})

    def patch(self, name, **kwargs):
        mocker = patch.object(updater, name, **kwargs)
        self.addCleanup(mocker.stop)
        return mocker.start()

    def test_new_release_publishes_validated_pair(self):
        updater.update(self.path)
        self.assertEqual(self.lock.read_bytes(), b"new lock")
        self.assertEqual(json.loads(self.path.read_bytes()), self.build.return_value)

    def test_build_failure_preserves_both_inputs(self):
        self.build.side_effect = RuntimeError("invalid runtime")
        with self.assertRaisesRegex(RuntimeError, "invalid runtime"):
            updater.update(self.path)
        self.assertEqual(self.lock.read_bytes(), b"original lock")
        self.assertEqual(json.loads(self.path.read_bytes()), self.current)

    def test_preserve_concurrent_changes(self):
        def edit_lock(*args):
            self.lock.write_bytes(b"user edit")
            return self.current
        self.build.side_effect = edit_lock
        with self.assertRaisesRegex(RuntimeError, "changed while validating"):
            updater.update(self.path)
        self.assertEqual(self.lock.read_bytes(), b"user edit")
        self.assertEqual(json.loads(self.path.read_bytes()), self.current)

    def test_same_pin_skips_lock_refresh_and_build(self):
        self.release.return_value = ("0.99.0", self.current["rev"])
        updater.update(self.path)
        self.refresh.assert_not_called()
        self.build.assert_not_called()

    def test_reject_moved_and_older_releases(self):
        for version in ("0.99.0", "0.9.10"):
            with self.subTest(version=version):
                self.release.return_value = (version, "f" * 40)
                with self.assertRaises(ValueError):
                    updater.update(self.path)
        self.refresh.assert_not_called()


class CodexReleaseMetadataTests(unittest.TestCase):
    def test_only_final_rust_release_tags(self):
        for tag, draft, prerelease in [
            ("rust-v1.0.0", True, False), ("rust-v1.0.0", False, True),
            ("rust-v1.0.0-alpha.1", False, False), ("other-v1.0.0", False, False),
        ]:
            with self.subTest(tag=tag, draft=draft, prerelease=prerelease):
                metadata = {"tag_name": tag, "draft": draft, "prerelease": prerelease}
                with patch.object(updater, "github", return_value=json.dumps(metadata).encode()) as api:
                    with self.assertRaises(ValueError):
                        updater.latest_stable()
                self.assertEqual(api.call_count, 1)

    def test_hash_from_requested_fixed_output_only(self):
        expected = "sha256-" + "B" * 43 + "="
        stderr = ("error: hash mismatch in fixed-output derivation '/vendor.drv':\n"
                  f"         specified: {updater.FAKE_HASH}\n            got:    {expected}\n")
        self.assertEqual(updater.reported_cargo_hash("/vendor.drv", stderr), expected)
        with self.assertRaises(RuntimeError):
            updater.reported_cargo_hash("/dependency.drv", stderr)

    def test_v8_metadata_checks_both_exact_artifacts(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo = Path(temporary)
            (repo / "codex-rs").mkdir()
            (repo / "codex-rs/Cargo.lock").write_text('[[package]]\nname = "v8"\nversion = "152.2.0"\n')
            folder = repo / "third_party/v8"
            folder.mkdir(parents=True)
            sums = folder / "rusty_v8_152_2_0.sha256"
            archive = "c" * 64 + "  librusty_v8_ptrcomp_sandbox_release_aarch64-apple-darwin.a.gz\n"
            binding = "d" * 64 + "  src_binding_ptrcomp_sandbox_release_aarch64-apple-darwin.rs\n"
            sums.write_text(archive + binding)
            self.assertEqual(updater.v8_metadata(repo), {
                "version": "152.2.0", "archiveHash": "c" * 64, "bindingHash": "d" * 64,
            })
            sums.write_text(archive + archive + binding)
            with self.assertRaisesRegex(ValueError, "expected one SHA-256"):
                updater.v8_metadata(repo)
