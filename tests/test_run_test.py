"""Scenario tests for exact-version package resolution and run_test commands."""

from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "test_package_installation"))

from citus_versions import parse_citus_version  # noqa: E402
from run_test import build_test_run  # noqa: E402


class ExactVersionInstallTest(unittest.TestCase):
    def test_revision_bump_pins_exact_deb_and_rpm_packages(self):
        deb = build_test_run("ubuntu", "noble", "18", "15.0.0.citus-2")
        self.assertEqual(deb["image_name"], "ubuntu:noble")
        self.assertEqual(deb["package_spec"], "postgresql-18-citus-15.0=15.0.0.citus-2")
        self.assertEqual(deb["git_ref"], "v15.0.0")
        self.assertEqual(deb["expected_citus_version"], "15.0.0")

        rpm = build_test_run("ol", "9", "18", "15.0.0.citus-2")
        self.assertEqual(rpm["image_name"], "oraclelinux:9")
        self.assertEqual(rpm["package_spec"], "citus150_18-15.0.0.citus-2.el9")
        self.assertIn("rpm/fix_ol9_pgdg_repo.sh", rpm["scripts"])

    def test_bare_stable_version_defaults_to_citus_revision_one(self):
        spec = parse_citus_version("15.0.0", "debian")
        self.assertEqual(
            spec.package_spec("17", "debian", "bookworm"),
            "postgresql-17-citus-15.0=15.0.0.citus-1",
        )

    def test_beta_release_uses_beta_package_names_for_deb_and_rpm(self):
        deb = parse_citus_version("15.0.0_beta1.citus-1", "ubuntu")
        self.assertEqual(
            deb.package_spec("18", "ubuntu", "noble"),
            "postgresql-18-citus-beta-15.0=15.0.0-beta1.citus-1",
        )
        self.assertEqual(deb.git_ref, "v15.0.0_beta1")

        rpm = parse_citus_version("15.0.0-beta1.citus-1", "el")
        self.assertEqual(
            rpm.package_spec("18", "el", "9"),
            "citus150_beta_18-15.0.0_beta1.citus-1.el9",
        )
        self.assertEqual(rpm.git_ref, "v15.0.0-beta1")

    def test_stable_nightly_converts_between_rpm_and_deb_versions(self):
        rpm_nightly = "15.1.0.citus-0.0.git.20260401.abc1234"
        full_sha = "abc1234567890abcdef1234567890abcdef12345"
        deb = build_test_run(
            "ubuntu", "noble", "18", rpm_nightly,
            channel="community-nightlies", citus_git_ref=full_sha,
        )
        self.assertEqual(
            deb["package_spec"],
            "postgresql-18-citus=15.1.0.citus~git.20260401.abc1234-1",
        )
        self.assertEqual(deb["expected_citus_version"], "+git.20260401.abc1234")
        self.assertEqual(deb["env"]["CITUS_GIT_REF"], full_sha)

        rpm = build_test_run(
            "el", "9", "18", rpm_nightly,
            channel="community-nightlies", smoke_only=True,
        )
        self.assertEqual(
            rpm["package_spec"],
            "citus151_18-15.1.0.citus-0.0.git.20260401.abc1234.el9",
        )

    def test_full_nightly_test_requires_explicit_citus_git_ref(self):
        with self.assertRaisesRegex(ValueError, "--citus-git-ref"):
            build_test_run(
                "el", "9", "18", "15.1.0.citus-0.0.git.20260401.abc1234",
                channel="community-nightlies", smoke_only=False,
            )

    def test_beta_cycle_nightly_uses_beta_name_only_on_rpm(self):
        rpm_nightly = "15.1.0.citus-0.0.git.20260401.abc1234"
        rpm = parse_citus_version(rpm_nightly, "el", rpm_beta=True)
        self.assertEqual(
            rpm.package_spec("18", "el", "9", channel="community-nightlies"),
            "citus151_beta_18-15.1.0.citus-0.0.git.20260401.abc1234.el9",
        )
        deb = parse_citus_version(rpm_nightly, "ubuntu", rpm_beta=True)
        self.assertEqual(
            deb.package_spec("18", "ubuntu", "noble", channel="community-nightlies"),
            "postgresql-18-citus=15.1.0.citus~git.20260401.abc1234-1",
        )

    def test_smoke_only_plan_skips_regression_test_scripts(self):
        run = build_test_run("ubuntu", "noble", "18", "15.0.0.citus-2", smoke_only=True)
        self.assertEqual(len(run["commands"]), 2)
        self.assertEqual(run["env"]["CITUS_SMOKE_ONLY"], "true")

    def test_local_deb_packages_run_smoke_checks_in_one_container(self):
        with tempfile.TemporaryDirectory() as tmp:
            pkg_dir = Path(tmp)
            (pkg_dir / "postgresql-18-citus-15.0_15.0.0.citus-2_amd64.deb").touch()
            (pkg_dir / "postgresql-17-citus-15.0_15.0.0.citus-2_amd64.deb").touch()
            (pkg_dir / "postgresql-18-citus-15.0-dbgsym_15.0.0.citus-2_amd64.deb").touch()
            run = build_test_run("ubuntu", "noble", "", "15.0.0.citus-2", local_packages=pkg_dir)

        self.assertEqual(run["image_name"], "ubuntu:noble")
        self.assertEqual(run["env"], {"CITUS_SMOKE_ONLY": "true"})
        self.assertEqual(
            run["packages"],
            [
                ("17", "postgresql-17-citus-15.0_15.0.0.citus-2_amd64.deb"),
                ("18", "postgresql-18-citus-15.0_15.0.0.citus-2_amd64.deb"),
            ],
        )
        self.assertEqual(len(run["commands"]), 4)
        self.assertIn(
            "/packages/postgresql-17-citus-15.0_15.0.0.citus-2_amd64.deb",
            run["commands"][0],
        )
        self.assertIn("bash /test_basics.sh 17 15.0.0", run["commands"][1])
        self.assertIn("bash /test_basics.sh 18 15.0.0", run["commands"][3])

    def test_local_rpm_packages_skip_debug_rpms_and_include_ol9_fix(self):
        with tempfile.TemporaryDirectory() as tmp:
            pkg_dir = Path(tmp)
            (pkg_dir / "citus150_18-15.0.0.citus-2.el9.x86_64.rpm").touch()
            (pkg_dir / "citus150_18-debuginfo-15.0.0.citus-2.el9.x86_64.rpm").touch()
            (pkg_dir / "citus150_18-debugsource-15.0.0.citus-2.el9.x86_64.rpm").touch()
            run = build_test_run("ol", "9", "", "15.0.0.citus-2", local_packages=pkg_dir)

        self.assertEqual(run["image_name"], "oraclelinux:9")
        self.assertIn("rpm/fix_ol9_pgdg_repo.sh", run["scripts"])
        self.assertEqual(run["packages"], [("18", "citus150_18-15.0.0.citus-2.el9.x86_64.rpm")])

    def test_local_packages_fails_when_directory_has_no_citus_packages(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "No Citus"):
                build_test_run("ubuntu", "noble", "", "15.0.0.citus-2", local_packages=Path(tmp))


if __name__ == "__main__":
    unittest.main()
