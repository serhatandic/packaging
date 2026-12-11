"""Scenario tests for scripts/release_helpers.py."""

from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from release_helpers import inspect_pkgvars  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
