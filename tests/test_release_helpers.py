"""Scenario tests for scripts/release_helpers.py."""

from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from release_helpers import (  # noqa: E402
    capture_nightly_version,
    inspect_pkgvars,
    pin_nightly_ref,
)


class ReleaseHelpersTest(unittest.TestCase):
    def test_inspect_pkgvars_reads_stable_revision_bump(self):
        with tempfile.TemporaryDirectory() as tmp:
            pkgvars = Path(tmp) / "pkgvars"
            pkgvars.write_text(
                "pkgname=citus\npkglatest=15.0.0.citus-2\n",
                encoding="utf-8",
            )
            info = inspect_pkgvars(pkgvars)

        self.assertEqual(info["package_version"], "15.0.0.citus-2")
        self.assertEqual(info["source_tag"], "v15.0.0")
        self.assertEqual(info["package_revision"], "2")
        self.assertEqual(info["base_version"], "15.0.0")
        self.assertEqual(info["is_beta"], "false")

    def test_inspect_pkgvars_reads_beta_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            pkgvars = Path(tmp) / "pkgvars"
            pkgvars.write_text(
                "pkgname=citus\npkglatest=15.0.0_beta1.citus-1\n",
                encoding="utf-8",
            )
            info = inspect_pkgvars(pkgvars)

        self.assertEqual(info["package_version"], "15.0.0_beta1.citus-1")
        self.assertEqual(info["source_tag"], "v15.0.0_beta1")
        self.assertEqual(info["package_revision"], "1")
        self.assertEqual(info["is_beta"], "true")

    def test_pin_nightly_ref_replaces_existing_ref_in_pkgvars(self):
        with tempfile.TemporaryDirectory() as tmp:
            pkgvars = Path(tmp) / "pkgvars"
            pkgvars.write_text(
                "pkgname=citus\npkglatest=15.0.0.citus-2\nnightlyref=main\n",
                encoding="utf-8",
            )
            pin_nightly_ref(pkgvars, "abc1234567890abcdef1234567890abcdef12345")
            text = pkgvars.read_text(encoding="utf-8")

        self.assertIn("nightlyref=abc1234567890abcdef1234567890abcdef12345\n", text)
        self.assertNotIn("nightlyref=main", text)

    def test_nightly_version_capture_distinguishes_stable_and_beta_cycles(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            stable_dir = tmp_path / "stable"
            stable_dir.mkdir()
            (
                stable_dir / "citus151_18-15.1.0.citus-0.0.git.20260401.abc1234.el8.x86_64.rpm"
            ).touch()
            (
                stable_dir
                / "citus151_18-debuginfo-15.1.0.citus-0.0.git.20260401.abc1234.el8.x86_64.rpm"
            ).touch()
            self.assertEqual(
                capture_nightly_version(stable_dir),
                {
                    "citus_version": "15.1.0.citus-0.0.git.20260401.abc1234",
                    "rpm_beta": "false",
                },
            )

            beta_dir = tmp_path / "beta"
            beta_dir.mkdir()
            (
                beta_dir / "citus151_beta_18-15.1.0.citus-0.0.git.20260401.abc1234.el8.x86_64.rpm"
            ).touch()
            self.assertEqual(
                capture_nightly_version(beta_dir),
                {
                    "citus_version": "15.1.0.citus-0.0.git.20260401.abc1234",
                    "rpm_beta": "true",
                },
            )


if __name__ == "__main__":
    unittest.main()
