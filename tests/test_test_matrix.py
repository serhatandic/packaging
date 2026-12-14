"""Scenario tests for scripts/test_matrix.py."""

from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from test_matrix import build_test_matrix  # noqa: E402

COMMUNITY_WF = (
    "jobs:\n  build_package:\n    strategy:\n      matrix:\n"
    "        platform:\n          - el/9\n          - ol/9\n          - ubuntu/noble\n"
)
NIGHTLY_WF = (
    "jobs:\n  build_package:\n    strategy:\n      matrix:\n"
    "        platform:\n          - el/8\n          - ubuntu/noble\n"
)
BASE_GIT_FILES = {
    "origin/all-citus:pkgvars": "pkgname=citus\npkglatest=15.0.0.citus-2\n",
    "origin/all-citus:postgres-matrix.yml": "version_matrix: []\n",
}


def _run_matrix(lookup, *, channel="community", citus_version="", extra_files=None):
    files = {**BASE_GIT_FILES, **(extra_files or {})}
    with tempfile.TemporaryDirectory() as fake_root:
        wf_dir = Path(fake_root) / ".github" / "workflows"
        wf_dir.mkdir(parents=True)
        (wf_dir / "reusable-build-package.yml").write_text(COMMUNITY_WF, encoding="utf-8")
        (wf_dir / "build-citus-community-nightlies.yml").write_text(NIGHTLY_WF, encoding="utf-8")
        return build_test_matrix(
            source_branch="all-citus",
            channel=channel,
            citus_version=citus_version,
            repo_root=Path(fake_root),
            git_show=lambda ref, path: files.get(f"{ref}:{path}"),
            get_pg_versions=lookup,
        )


class TestMatrixTest(unittest.TestCase):
    def test_community_release_reads_workflow_platforms_and_passes_exclude_file(self):
        seen_excludes: list[bool] = []

        def lookup(platform: str, input_dir: str, pkg_ver: str | None):
            seen_excludes.append((Path(input_dir) / "pg_exclude.yml").is_file())
            self.assertIsNone(pkg_ver)
            return (["18"], ["18", "19"]) if platform == "ol/9" else (["17", "18"], ["18", "19"])

        result = _run_matrix(
            lookup,
            extra_files={"origin/all-citus:pg_exclude.yml": "exclude: {}\n"},
        )
        self.assertEqual(result["citus_version"], "15.0.0.citus-2")
        self.assertEqual(
            result["matrix"]["include"],
            [
                {"platform": "el/9", "pg_version": "17"},
                {"platform": "el/9", "pg_version": "18"},
                {"platform": "ol/9", "pg_version": "18"},
                {"platform": "ubuntu/noble", "pg_version": "17"},
                {"platform": "ubuntu/noble", "pg_version": "18"},
            ],
        )
        self.assertTrue(all(seen_excludes))

    def test_explicit_citus_version_passes_base_version_override_to_tools(self):
        seen_versions: list[str | None] = []

        def lookup(_platform: str, _input_dir: str, pkg_ver: str | None):
            seen_versions.append(pkg_ver)
            return (["16", "17"], ["18"])

        result = _run_matrix(lookup, citus_version="14.0.0")
        self.assertEqual(result["citus_version"], "14.0.0.citus-1")
        self.assertEqual(seen_versions, ["14.0.0", "14.0.0", "14.0.0"])

    def test_nightly_channel_reads_nightly_workflow_and_uses_branch_pkgvars(self):
        seen_overrides: list[str | None] = []

        def lookup(_platform: str, _input_dir: str, pkg_ver: str | None):
            seen_overrides.append(pkg_ver)
            return (["17", "18"], ["17", "18", "19"])

        result = _run_matrix(
            lookup,
            channel="community-nightlies",
            citus_version="15.1.0.citus-0.0.git.20260401.abc1234",
        )
        self.assertEqual(result["citus_version"], "15.1.0.citus-0.0.git.20260401.abc1234")
        self.assertEqual(len(result["matrix"]["include"]), 6)
        platforms = {entry["platform"] for entry in result["matrix"]["include"]}
        self.assertEqual(platforms, {"el/8", "ubuntu/noble"})
        self.assertEqual(seen_overrides, [None, None])

    def test_missing_major_row_error_from_tools_propagates(self):
        def failing_lookup(_platform: str, _input_dir: str, _pkg_ver: str | None):
            raise ValueError("No postgres-matrix.yml entry found for Citus 99.0")

        with self.assertRaisesRegex(ValueError, "99.0"):
            _run_matrix(failing_lookup, citus_version="99.0.0.citus-1")

    def test_empty_matrix_fails_loudly(self):
        with self.assertRaisesRegex(ValueError, "empty"):
            _run_matrix(lambda _p, _d, _v: ([], []))


if __name__ == "__main__":
    unittest.main()
