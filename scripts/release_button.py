#!/usr/bin/env python3
"""Planning and tracking-issue helpers for the Citus Release workflow."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
from typing import Callable

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from citus_versions import (  # noqa: E402
    parse_citus_tag,
    read_pkgvars,
    write_github_output,
)

RELEASE_LABEL = "release_checklist"


def parse_package_revision(raw_value: str | int) -> int:
    try:
        numeric = float(str(raw_value).strip())
    except ValueError as exc:
        raise ValueError(
            f"package_revision must be a whole number 1..9, got '{raw_value}'."
        ) from exc
    if not numeric.is_integer() or not (1 <= int(numeric) <= 9):
        raise ValueError(
            f"package_revision must be a whole number 1..9, got '{raw_value}'."
        )
    return int(numeric)


def _default_run_gh(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=False)


def _gh(
    args: list[str],
    run_gh: Callable[[list[str]], subprocess.CompletedProcess[str]],
) -> str:
    result = run_gh(args)
    if result.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args[:2])} failed: {result.stderr.strip()}")
    return result.stdout


def _default_tag_exists(citus_repo: str, tag: str) -> bool:
    return _default_run_gh(["api", f"repos/{citus_repo}/git/ref/tags/{tag}"]).returncode == 0


def _default_pg_versions(matrix_path: Path, base_version: str) -> list[str]:
    from tools.packaging_automation.common_tool_methods import (
        get_supported_postgres_release_versions,
    )

    return list(get_supported_postgres_release_versions(str(matrix_path), base_version))


def plan_release(
    citus_tag: str,
    package_revision: str | int,
    all_citus_dir: Path,
    pgxn_citus_dir: Path,
    citus_repo: str = "citusdata/citus",
    tag_exists: Callable[[str, str], bool] = _default_tag_exists,
    pg_versions_resolver: Callable[[Path, str], list[str]] = _default_pg_versions,
) -> dict[str, str]:
    parsed = parse_citus_tag(citus_tag)
    revision = parse_package_revision(package_revision)

    if not tag_exists(citus_repo, parsed.tag):
        raise ValueError(f"Tag '{parsed.tag}' was not found in {citus_repo}.")

    matrix_path = all_citus_dir / "postgres-matrix.yml"
    pg_versions = pg_versions_resolver(matrix_path, parsed.base_version)
    if not pg_versions:
        raise ValueError(
            f"No supported PostgreSQL versions found in '{matrix_path}' for {parsed.base_version}."
        )
    pg_min_major = min(int(v) for v in pg_versions)

    current_all_citus = read_pkgvars(all_citus_dir / "pkgvars").get("pkglatest", "")
    package_version = f"{parsed.raw_version}.citus-{revision}"
    if current_all_citus == package_version:
        update_all_citus = False
        all_citus_reason = f"all-citus is already at {package_version}"
    else:
        update_all_citus = True
        all_citus_reason = f"updating all-citus from {current_all_citus} to {package_version}"

    current_pgxn = read_pkgvars(pgxn_citus_dir / "pkgvars").get("pkglatest", "").strip()
    try:
        current_pgxn_tag = parse_citus_tag(f"v{current_pgxn}")
    except ValueError as exc:
        raise ValueError(f"Unsupported PGXN version in pkgvars: '{current_pgxn}'") from exc
    if current_pgxn_tag.is_prerelease:
        raise ValueError(f"Unsupported PGXN version in pkgvars: '{current_pgxn}'")

    if parsed.is_prerelease:
        update_pgxn = False
        pgxn_reason = f"skipped: prerelease {parsed.tag} is not published to PGXN"
    elif parsed.release_tuple > current_pgxn_tag.release_tuple:
        update_pgxn = True
        pgxn_reason = f"updating PGXN from {current_pgxn} to {parsed.base_version}"
    else:
        update_pgxn = False
        pgxn_reason = f"skipped: PGXN is already at {current_pgxn}"

    return {
        "citus_tag": parsed.tag,
        "citus_version": parsed.raw_version,
        "package_revision": str(revision),
        "package_version": package_version,
        "pg_min_major": str(pg_min_major),
        "release_branch": f"release/citus-{parsed.tag}",
        "pgxn_branch": f"release/pgxn-{parsed.tag}",
        "update_all_citus": "true" if update_all_citus else "false",
        "all_citus_reason": all_citus_reason,
        "update_pgxn": "true" if update_pgxn else "false",
        "pgxn_reason": pgxn_reason,
        "is_prerelease": "true" if parsed.is_prerelease else "false",
    }


def render_issue_body(
    citus_tag: str,
    package_version: str,
    all_citus_pr: str,
    all_citus_reason: str,
    pgxn_pr: str,
    pgxn_reason: str,
) -> str:
    if all_citus_pr:
        all_citus_line = f"- [ ] Review and merge the `all-citus` PR: {all_citus_pr}"
    elif all_citus_reason.startswith("all-citus is already"):
        all_citus_line = f"- [x] `all-citus`: {all_citus_reason}"
    else:
        all_citus_line = f"- [ ] `all-citus`: PR not created ({all_citus_reason}); check workflow"

    if pgxn_pr:
        pgxn_line = f"- [ ] Review and merge the `pgxn-citus` PR: {pgxn_pr}"
    elif pgxn_reason.startswith("skipped:"):
        pgxn_line = f"- [x] `pgxn-citus`: {pgxn_reason}"
    else:
        pgxn_line = f"- [ ] `pgxn-citus`: PR not created ({pgxn_reason}); check workflow"

    lines = [
        f"Tracking issue for Citus `{citus_tag}` (`{package_version}`).",
        "",
        "## OS packages (`all-citus`)",
        all_citus_line,
        "- [ ] Confirm the post-merge workflow builds, uploads, and verifies packages.",
        (
            "- Note: a packaging content fix after publishing requires re-running "
            "the Citus Release workflow with a new `package_revision` number."
        ),
        "",
        "## Docker (`citusdata/docker`)",
        (
            "- [ ] Confirm `citusdata/docker` ran after package verification. "
            "Docker decides whether to open a PR; see `docker_release_policy.py` "
            "in `citusdata/tools`."
        ),
        (
            "- [ ] If a Docker PR was opened, review and merge it, then verify the "
            "published tags on Docker Hub."
        ),
        "",
        "## PGXN (`pgxn-citus`)",
        pgxn_line,
    ]
    if pgxn_pr or not pgxn_reason.startswith("skipped:"):
        lines.append("- [ ] Confirm the new release appears on PGXN after merge.")
    lines.extend(
        [
            "",
            "## PGDG",
            (
                "- [ ] Open a feature request in the PGDG RPM Redmine "
                "(https://redmine.postgresql.org/projects/pgrpms/issues/new) "
                "to update Citus."
            ),
            "- [ ] Confirm the updated Citus package is available in the PGDG RPM repo.",
        ]
    )
    return "\n".join(lines) + "\n"


def create_or_update_issue(
    repo: str,
    citus_tag: str,
    package_version: str,
    all_citus_pr: str = "",
    all_citus_reason: str = "",
    pgxn_pr: str = "",
    pgxn_reason: str = "",
    run_gh: Callable[[list[str]], subprocess.CompletedProcess[str]] = _default_run_gh,
) -> str:
    title = f"Release {citus_tag}"
    body = render_issue_body(
        citus_tag,
        package_version,
        all_citus_pr.strip(),
        all_citus_reason.strip(),
        pgxn_pr.strip(),
        pgxn_reason.strip(),
    )
    listed = _gh(
        [
            "issue", "list", "--repo", repo, "--state", "open",
            "--label", RELEASE_LABEL, "--search", f'"{title}" in:title',
            "--json", "number,title,url",
        ],
        run_gh,
    )
    match = next((i for i in json.loads(listed or "[]") if i.get("title") == title), None)
    if match:
        _gh(["issue", "edit", str(match["number"]), "--repo", repo, "--body", body], run_gh)
        return str(match["url"])
    created = _gh(
        [
            "issue", "create", "--repo", repo, "--title", title,
            "--label", RELEASE_LABEL, "--body", body,
        ],
        run_gh,
    )
    return (created.strip().splitlines() or [""])[-1]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Citus Release workflow helpers.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    plan_cmd = subparsers.add_parser("plan", help="Validate inputs and plan release PRs.")
    plan_cmd.add_argument("--citus-tag", required=True)
    plan_cmd.add_argument("--package-revision", default="1")
    plan_cmd.add_argument("--all-citus-dir", required=True)
    plan_cmd.add_argument("--pgxn-citus-dir", required=True)
    plan_cmd.add_argument("--citus-repo", default="citusdata/citus")
    plan_cmd.add_argument("--github-output", default="")

    issue_cmd = subparsers.add_parser(
        "create-or-update-issue",
        help="Create or update the release tracking issue.",
    )
    issue_cmd.add_argument("--repo", required=True)
    issue_cmd.add_argument("--citus-tag", required=True)
    issue_cmd.add_argument("--package-version", required=True)
    issue_cmd.add_argument("--all-citus-pr", default="")
    issue_cmd.add_argument("--all-citus-reason", default="")
    issue_cmd.add_argument("--pgxn-pr", default="")
    issue_cmd.add_argument("--pgxn-reason", default="")
    issue_cmd.add_argument("--github-output", default="")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "plan":
        outputs = plan_release(
            citus_tag=args.citus_tag,
            package_revision=args.package_revision,
            all_citus_dir=Path(args.all_citus_dir),
            pgxn_citus_dir=Path(args.pgxn_citus_dir),
            citus_repo=args.citus_repo,
        )
    else:
        issue_url = create_or_update_issue(
            repo=args.repo,
            citus_tag=args.citus_tag,
            package_version=args.package_version,
            all_citus_pr=args.all_citus_pr,
            all_citus_reason=args.all_citus_reason,
            pgxn_pr=args.pgxn_pr,
            pgxn_reason=args.pgxn_reason,
        )
        outputs = {"issue_url": issue_url}
    write_github_output(outputs, output_path=args.github_output or None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
