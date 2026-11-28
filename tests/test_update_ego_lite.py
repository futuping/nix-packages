import json
from pathlib import Path
import plistlib
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from scripts import update_ego_lite


class UpdateEgoLiteTests(unittest.TestCase):
    digest = "ab" * 32
    version_id = "test-S3_version.id"

    def source(self, **overrides):
        source = {
            "version": "0.4.5.5",
            "bundleVersion": "4.5.5",
            "url": update_ego_lite.DOWNLOAD_URL,
            "hash": update_ego_lite.sri_sha256(self.digest),
            "upstreamHash": f"sha256:{self.digest}",
            "s3VersionId": self.version_id,
        }
        source.update(overrides)
        return source

    def write_source(self, directory: str, source=None) -> Path:
        path = Path(directory) / "ego-lite-source.json"
        path.write_text(json.dumps(source or self.source(), indent=2) + "\n")
        return path

    def mocked_upstream(self, *, version="0.4.5.5", bundle_version="4.5.5"):
        return (
            mock.patch.object(
                update_ego_lite,
                "download_artifact",
                return_value=(self.digest, self.digest, self.version_id),
            ),
            mock.patch.object(
                update_ego_lite,
                "inspect_application",
                return_value=(version, bundle_version),
            ),
        )

    def test_version_key_rejects_non_numeric_version(self):
        with self.assertRaisesRegex(update_ego_lite.UpdateError, "invalid application"):
            update_ego_lite.version_key("0.4.6-beta.1")

    def test_validate_download_url_rejects_unreviewed_host(self):
        with self.assertRaisesRegex(update_ego_lite.UpdateError, "unexpected download"):
            update_ego_lite.validate_download_url(
                "https://example.com/setup/macos/arm64/egolite.dmg"
            )

    def test_download_url_tracks_the_public_apple_silicon_release(self):
        self.assertEqual(
            update_ego_lite.DOWNLOAD_URL,
            "https://cdn.ego.app/setup/macos/arm64/egolite.dmg",
        )
        update_ego_lite.validate_download_url(update_ego_lite.DOWNLOAD_URL)

    def test_validate_download_url_rejects_other_channels_and_architectures(self):
        for url in (
            "https://cdn.ego.app/channel/egobrowser_npx_referral/"
            "setup/macos/arm64/egolite.dmg",
            "https://cdn.ego.app/setup/macos/x64/egolite.dmg",
            "https://cdn.ego.app/setup/macos/arm64/egolite.dmg?channel=preview",
        ):
            with self.subTest(url=url), self.assertRaisesRegex(
                update_ego_lite.UpdateError, "unexpected download"
            ):
                update_ego_lite.validate_download_url(url)

    def test_response_validators_accept_expected_metadata(self):
        headers = {
            "Content-Type": "application/x-apple-diskimage",
            "Content-Length": "129152669",
            "X-Amz-Meta-Sha256": self.digest,
            "X-Amz-Version-Id": self.version_id,
        }

        self.assertEqual(
            update_ego_lite.response_validators(headers),
            (129152669, self.digest, self.version_id),
        )

    def test_response_validators_reject_oversized_download(self):
        headers = {
            "Content-Type": "application/x-apple-diskimage",
            "Content-Length": str(update_ego_lite.MAX_DOWNLOAD_BYTES + 1),
            "X-Amz-Meta-Sha256": self.digest,
            "X-Amz-Version-Id": self.version_id,
        }

        with self.assertRaisesRegex(update_ego_lite.UpdateError, "content length"):
            update_ego_lite.response_validators(headers)

    def test_read_source_rejects_unexpected_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_source(directory, {**self.source(), "extra": "value"})

            with self.assertRaisesRegex(update_ego_lite.UpdateError, "source keys"):
                update_ego_lite.read_source(path)

    def test_read_source_rejects_mismatched_hashes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_source(
                directory,
                self.source(hash=update_ego_lite.sri_sha256("cd" * 32)),
            )

            with self.assertRaisesRegex(update_ego_lite.UpdateError, "does not match"):
                update_ego_lite.read_source(path)

    def test_update_leaves_current_source_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_source(directory)
            before = path.read_bytes()
            download, inspect = self.mocked_upstream()

            with download, inspect:
                changed = update_ego_lite.update(path)

            self.assertFalse(changed)
            self.assertEqual(path.read_bytes(), before)

    def test_update_rejects_same_version_artifact_mutation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_source(directory, self.source(
                hash=update_ego_lite.sri_sha256("cd" * 32),
                upstreamHash=f"sha256:{'cd' * 32}",
                s3VersionId="old-version",
            ))
            before = path.read_bytes()
            download, inspect = self.mocked_upstream()

            with download, inspect, self.assertRaisesRegex(
                update_ego_lite.UpdateError, "changed; manual review"
            ):
                update_ego_lite.update(path)

            self.assertEqual(path.read_bytes(), before)

    def test_update_ignores_s3_version_only_change_without_rewriting_source(self):
        for check in (False, True):
            with self.subTest(check=check), tempfile.TemporaryDirectory() as directory:
                path = self.write_source(directory, self.source(s3VersionId="old-version"))
                before = path.read_bytes()
                download, inspect = self.mocked_upstream()

                with download, inspect:
                    changed = update_ego_lite.update(path, check=check)

                self.assertFalse(changed)
                self.assertEqual(path.read_bytes(), before)

    def test_update_rejects_same_version_bundle_metadata_mutation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_source(directory)
            before = path.read_bytes()
            download, inspect = self.mocked_upstream(bundle_version="4.5.6")

            with download, inspect, self.assertRaisesRegex(
                update_ego_lite.UpdateError, "changed; manual review"
            ):
                update_ego_lite.update(path)

            self.assertEqual(path.read_bytes(), before)

    def test_update_rejects_downgrade(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_source(
                directory,
                self.source(version="0.4.6.0", bundleVersion="4.6.0"),
            )
            download, inspect = self.mocked_upstream()

            with download, inspect, self.assertRaisesRegex(
                update_ego_lite.UpdateError, "newer than upstream"
            ):
                update_ego_lite.update(path)

    def test_update_writes_newer_version_atomically(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_source(directory)
            download, inspect = self.mocked_upstream(
                version="0.4.6.0", bundle_version="4.6.0"
            )

            with download, inspect:
                changed = update_ego_lite.update(path)

            self.assertTrue(changed)
            self.assertEqual(
                json.loads(path.read_text()),
                self.source(version="0.4.6.0", bundleVersion="4.6.0"),
            )

    def test_check_reports_newer_version_without_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_source(directory)
            before = path.read_bytes()
            download, inspect = self.mocked_upstream(
                version="0.4.6.0", bundle_version="4.6.0"
            )

            with download, inspect, mock.patch.object(update_ego_lite, "import_snapshot") as seed:
                changed = update_ego_lite.update(path, check=True, nix_store="/nix-store")

            self.assertTrue(changed)
            self.assertEqual(path.read_bytes(), before)
            seed.assert_not_called()

    def test_import_keeps_the_verified_snapshot_until_before_source_publication(self):
        for version, bundle_version in (("0.4.5.5", "4.5.5"), ("0.4.6.0", "4.6.0")):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as directory:
                path = self.write_source(directory)
                before = path.read_bytes()

                def download(_url, artifact):
                    artifact.write_bytes(b"snapshot of the official DMG")
                    return self.digest, self.digest, self.version_id

                def seed(nix_store, artifact, digest):
                    self.assertEqual(nix_store, "/nix-store")
                    self.assertEqual(artifact.name, "egolite.dmg")
                    self.assertEqual(artifact.read_bytes(), b"snapshot of the official DMG")
                    self.assertEqual(digest, self.digest)
                    self.assertEqual(path.read_bytes(), before)

                with (
                    mock.patch.object(update_ego_lite, "download_artifact", side_effect=download) as fetch,
                    mock.patch.object(update_ego_lite, "inspect_application", return_value=(version, bundle_version)),
                    mock.patch.object(update_ego_lite, "import_snapshot", side_effect=seed) as imported,
                ):
                    changed = update_ego_lite.update(path, nix_store="/nix-store")

                fetch.assert_called_once()
                imported.assert_called_once()
                self.assertEqual(changed, version == "0.4.6.0")
                self.assertEqual(json.loads(path.read_text())["version"], version)

    def test_mismatched_imported_hash_leaves_newer_candidate_unpublished(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_source(directory)
            before = path.read_bytes()
            download, inspect = self.mocked_upstream(version="0.4.6.0", bundle_version="4.6.0")

            with (
                download,
                inspect,
                mock.patch.object(update_ego_lite, "command_output", side_effect=[
                    "/nix/store/expected-egolite.dmg", "/nix/store/other-egolite.dmg"
                ]) as command,
                self.assertRaisesRegex(update_ego_lite.UpdateError, "does not match its verified SHA-256"),
            ):
                update_ego_lite.update(path, nix_store="/nix-store")

            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(command.call_args_list[0].args[0], [
                "/nix-store", "--print-fixed-path", "sha256", self.digest, "egolite.dmg"
            ])
            self.assertEqual(command.call_args_list[1].args[0][:3], [
                "/nix-store", "--add-fixed", "sha256"
            ])

    def application_commands(self, *, invalid_signature=False, copy_failure=False):
        def command_result(command):
            output = ""
            error = ""
            status = 0
            if command[:2] == ["/usr/bin/hdiutil", "attach"]:
                app = Path(command[-1]) / update_ego_lite.APP_NAME
                contents = app / "Contents"
                contents.mkdir(parents=True)
                (contents / "Info.plist").write_bytes(plistlib.dumps({
                    "CFBundleIdentifier": update_ego_lite.BUNDLE_ID,
                    "CFBundleShortVersionString": "0.5.1.13",
                    "CFBundleVersion": "5.1.13",
                    "CFBundleExecutable": update_ego_lite.EXECUTABLE_NAME,
                }))
                helper = contents / (
                    "Frameworks/ego Framework.framework/Versions/Current/"
                    "Helpers/ego-browser"
                )
                helper.parent.mkdir(parents=True)
                helper.write_bytes(b"upstream executable")
                helper.chmod(0o755)
            elif command[0] == "/usr/bin/ditto":
                if copy_failure:
                    status, error = 1, "copy failed"
                else:
                    shutil.copytree(command[-2], command[-1])
            elif command[0] == "/usr/bin/lipo":
                output = "arm64"
            elif command[:2] == ["/usr/bin/codesign", "-dv"]:
                error = (
                    f"TeamIdentifier={update_ego_lite.TEAM_ID}\n"
                    f"Authority={update_ego_lite.SIGNING_AUTHORITY}\n"
                )
            elif command[:2] == ["/usr/bin/codesign", "--verify"]:
                self.assertNotIn("mount", Path(command[-1]).parts)
                if invalid_signature:
                    status, error = 1, "a sealed resource is missing or invalid"
            return subprocess.CompletedProcess(command, status, output, error)
        return command_result

    def test_inspect_validates_the_copied_bundle_without_resigning(self):
        with mock.patch.object(update_ego_lite.sys, "platform", "darwin"), \
             mock.patch.object(update_ego_lite, "run",
                               side_effect=self.application_commands()) as run:
            self.assertEqual(
                update_ego_lite.inspect_application(Path("installer.dmg")),
                ("0.5.1.13", "5.1.13"),
            )
        commands = [call.args[0] for call in run.call_args_list]
        self.assertTrue(any(cmd[:2] == ["/usr/bin/ditto", "--norsrc"] for cmd in commands))
        self.assertFalse(any("--sign" in cmd for cmd in commands))
        self.assertEqual(commands[-1][:2], ["/usr/bin/hdiutil", "detach"])

    def test_inspect_still_rejects_invalid_signatures_and_detaches(self):
        with mock.patch.object(update_ego_lite.sys, "platform", "darwin"), \
             mock.patch.object(update_ego_lite, "run", side_effect=
                               self.application_commands(invalid_signature=True)) as run:
            with self.assertRaisesRegex(update_ego_lite.UpdateError, "signature verification failed"):
                update_ego_lite.inspect_application(Path("installer.dmg"))
        self.assertEqual(run.call_args.args[0][:2], ["/usr/bin/hdiutil", "detach"])

    def test_inspect_rejects_failed_copy_and_detaches(self):
        with mock.patch.object(update_ego_lite.sys, "platform", "darwin"), \
             mock.patch.object(update_ego_lite, "run", side_effect=
                               self.application_commands(copy_failure=True)) as run:
            with self.assertRaisesRegex(update_ego_lite.UpdateError, "copy application"):
                update_ego_lite.inspect_application(Path("installer.dmg"))
        self.assertEqual(run.call_args.args[0][:2], ["/usr/bin/hdiutil", "detach"])


if __name__ == "__main__":
    unittest.main()
