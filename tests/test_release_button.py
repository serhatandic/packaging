"""Scenario tests for scripts/release_button.py."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from release_button import (  # noqa: E402
    create_or_update_issue,
    plan_release,
    render_issue_body,
)


def _plan(
    citus_tag: str,
    package_revision: str | int = 1,
    *,
    all_citus_pkglatest: str = "15.0.0.citus-1",
    pgxn_pkglatest: str = "15.0.0",
    tag_exists: bool = True,
    pg_versions: list[str] | None = None,
) -> dict[str, str]:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        all_citus, pgxn_citus = root / "all-citus", root / "pgxn-citus"
        all_citus.mkdir()
        pgxn_citus.mkdir()
        (all_citus / "pkgvars").write_text(
            f"pkgname=citus\npkglatest={all_citus_pkglatest}\n", encoding="utf-8"
        )
        (all_citus / "postgres-matrix.yml").write_text("version_matrix: []\n", encoding="utf-8")
        (pgxn_citus / "pkgvars").write_text(
            f"pkgname=citus\npkglatest={pgxn_pkglatest}\n", encoding="utf-8"
        )
        return plan_release(
            citus_tag=citus_tag,
            package_revision=package_revision,
            all_citus_dir=all_citus,
            pgxn_citus_dir=pgxn_citus,
            tag_exists=lambda _r, _t: tag_exists,
            pg_versions_resolver=lambda _m, _v: pg_versions or ["16", "17", "18"],
        )


def _fake_gh(existing_issues: list[dict[str, object]], created_url: str = ""):
    calls: list[list[str]] = []

    def run_gh(args: list[str]) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        if args[:2] == ["issue", "list"]:
            return subprocess.CompletedProcess(
                args, 0, stdout=json.dumps(existing_issues), stderr=""
            )
        if args[:2] == ["issue", "create"]:
            return subprocess.CompletedProcess(args, 0, stdout=f"{created_url}\n", stderr="")
        if args[:2] == ["issue", "edit"]:
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
        raise AssertionError(f"Unexpected gh command: {args}")

    return calls, run_gh


class ReleaseButtonPlanTest(unittest.TestCase):
    def test_newer_stable_release_plans_both_all_citus_and_pgxn(self):
        plan = _plan("v15.1.0", pg_versions=["17", "18", "19"])
        self.assertEqual(plan["citus_tag"], "v15.1.0")
        self.assertEqual(plan["citus_version"], "15.1.0")
        self.assertEqual(plan["package_revision"], "1")
        self.assertEqual(plan["package_version"], "15.1.0.citus-1")
        self.assertEqual(plan["pg_min_major"], "17")
        self.assertEqual(plan["update_all_citus"], "true")
        self.assertEqual(plan["update_pgxn"], "true")

    def test_package_revision_bump_updates_all_citus_and_skips_pgxn(self):
        plan = _plan("v15.0.0", package_revision="2")
        self.assertEqual(plan["package_version"], "15.0.0.citus-2")
        self.assertEqual(plan["update_all_citus"], "true")
        self.assertEqual(plan["update_pgxn"], "false")
        self.assertIn("already at 15.0.0", plan["pgxn_reason"])

    def test_rerun_at_current_package_version_skips_all_citus(self):
        plan = _plan("v15.0.0", package_revision="2", all_citus_pkglatest="15.0.0.citus-2")
        self.assertEqual(plan["update_all_citus"], "false")
        self.assertEqual(plan["update_pgxn"], "false")

    def test_prerelease_updates_all_citus_and_skips_pgxn(self):
        plan = _plan("v15.1.0_beta1")
        self.assertEqual(plan["package_version"], "15.1.0_beta1.citus-1")
        self.assertEqual(plan["update_all_citus"], "true")
        self.assertEqual(plan["update_pgxn"], "false")
        self.assertEqual(plan["is_prerelease"], "true")

    def test_missing_git_tag_fails_before_opening_prs(self):
        with self.assertRaisesRegex(ValueError, "was not found"):
            _plan("v99.0.0", tag_exists=False)


class ReleaseButtonIssueTest(unittest.TestCase):
    def test_creates_new_issue_when_only_different_tag_issue_is_open(self):
        existing = [{"number": 42, "title": "Release v15.1.0-beta1", "url": "https://ex/42"}]
        calls, run_gh = _fake_gh(existing, created_url="https://ex/99")
        url = create_or_update_issue(
            repo="citusdata/packaging",
            citus_tag="v15.1.0",
            package_version="15.1.0.citus-1",
            all_citus_pr="https://ex/pull/1300",
            pgxn_pr="https://ex/pull/1301",
            run_gh=run_gh,
        )
        self.assertEqual(url, "https://ex/99")
        self.assertEqual(calls[1][:2], ["issue", "create"])
        self.assertIn("release_checklist", calls[1])

    def test_updates_existing_matching_release_issue_on_rerun(self):
        existing = [{"number": 99, "title": "Release v15.1.0", "url": "https://ex/99"}]
        calls, run_gh = _fake_gh(existing)
        url = create_or_update_issue(
            repo="citusdata/packaging",
            citus_tag="v15.1.0",
            package_version="15.1.0.citus-2",
            all_citus_pr="https://ex/pull/1300",
            pgxn_reason="skipped: PGXN is already at 15.1.0",
            run_gh=run_gh,
        )
        self.assertEqual(url, "https://ex/99")
        self.assertEqual(calls[1][:3], ["issue", "edit", "99"])

    def test_issue_body_mentions_package_revision_and_docker_policy_pointer(self):
        body = render_issue_body(
            citus_tag="v15.1.0",
            package_version="15.1.0.citus-1",
            all_citus_pr="https://ex/pull/1300",
            all_citus_reason="",
            pgxn_pr="",
            pgxn_reason="skipped: PGXN is already at 15.1.0",
        )
        self.assertIn("package_revision", body)
        self.assertIn("docker_release_policy.py", body)

    def test_issue_body_flags_missing_pr_when_prepare_job_fails(self):
        body = render_issue_body(
            citus_tag="v15.1.0",
            package_version="15.1.0.citus-1",
            all_citus_pr="",
            all_citus_reason="updating all-citus from 15.0.0.citus-2 to 15.1.0.citus-1",
            pgxn_pr="",
            pgxn_reason="updating PGXN from 15.0.0 to 15.1.0",
        )
        self.assertIn("`all-citus`: PR not created", body)
        self.assertIn("`pgxn-citus`: PR not created", body)
        self.assertIn("appears on PGXN after merge", body)


if __name__ == "__main__":
    unittest.main()
