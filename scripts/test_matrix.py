#!/usr/bin/env python3
"""Build the install-test matrix from packaging workflows and tools PG rules."""

import argparse
from collections.abc import Callable
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import yaml

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from citus_versions import (  # noqa: E402
    parse_citus_version,
    parse_pkgvars_text,
    write_github_output,
)

COMMUNITY_WORKFLOW = ".github/workflows/build-package.yml"
NIGHTLY_WORKFLOW = ".github/workflows/build-citus-community-nightlies.yml"

PgVersionsFn = Callable[[str, str, str | None], tuple[list[str], list[str]]]
GitShowFn = Callable[[str, str], str | None]


def git_show_file(ref: str, rel_path: str) -> str | None:
    result = subprocess.run(
        ["git", "show", f"{ref}:{rel_path}"],
        capture_output=True,
        text=True,
    )
    return result.stdout if result.returncode == 0 else None


def read_workflow_platforms(yaml_text: str, label: str) -> list[str]:
    data = yaml.safe_load(yaml_text) or {}
    try:
        platforms = data["jobs"]["build_package"]["strategy"]["matrix"]["platform"]
    except (KeyError, TypeError) as exc:
        raise ValueError(f"Could not read platform matrix from {label}.") from exc
    if not isinstance(platforms, list) or not platforms:
        raise ValueError(f"Platform matrix in {label} is empty.")
    return [str(item) for item in platforms]


def _tools_get_postgres_versions(
    platform: str,
    input_files_dir: str,
    package_version: str | None = None,
) -> tuple[list[str], list[str]]:
    from tools.packaging_automation.citus_package import get_postgres_versions

    return get_postgres_versions(platform, input_files_dir, package_version=package_version)


def build_test_matrix(
    *,
    source_branch: str,
    channel: str = "community",
    citus_version: str = "",
    repo_root: Path = REPO_ROOT,
    git_show: GitShowFn = git_show_file,
    get_pg_versions: PgVersionsFn = _tools_get_postgres_versions,
) -> dict[str, object]:
    if channel not in ("community", "community-nightlies"):
        raise ValueError(f"Unsupported channel: '{channel}'")

    source_ref = f"origin/{source_branch}"
    pkgvars_text = git_show(source_ref, "pkgvars")
    matrix_text = git_show(source_ref, "postgres-matrix.yml")
    if pkgvars_text is None or matrix_text is None:
        raise ValueError(f"Missing pkgvars or postgres-matrix.yml on '{source_ref}'.")
    exclude_text = git_show(source_ref, "pg_exclude.yml")

    requested = citus_version.strip()
    override_version: str | None = None
    if channel == "community-nightlies":
        if not requested:
            raise ValueError("citus_version is required for community-nightlies.")
        if not parse_citus_version(requested, "el").is_nightly:
            raise ValueError(f"Expected a nightly version for community-nightlies: '{requested}'.")
        resolved_version = requested
        wf_path = repo_root / NIGHTLY_WORKFLOW
        if not wf_path.is_file():
            raise ValueError(f"Nightly workflow not found at '{wf_path}'.")
        platforms = read_workflow_platforms(wf_path.read_text(encoding="utf-8"), str(wf_path))
    else:
        if requested:
            spec = parse_citus_version(requested, "el")
            if spec.is_nightly:
                raise ValueError(f"Nightly version '{requested}' requires community-nightlies.")
            override_version = spec.base_version
            resolved_version = requested if ".citus-" in requested else f"{requested}.citus-1"
        else:
            resolved_version = parse_pkgvars_text(pkgvars_text).get("pkglatest", "").strip()
            if not resolved_version:
                raise ValueError(f"pkglatest is missing in '{source_ref}:pkgvars'.")
        wf_text = git_show(source_ref, COMMUNITY_WORKFLOW)
        if wf_text is None:
            raise ValueError(f"Required file '{COMMUNITY_WORKFLOW}' not found on '{source_ref}'.")
        platforms = read_workflow_platforms(wf_text, f"{source_ref}:{COMMUNITY_WORKFLOW}")

    include: list[dict[str, str]] = []
    # tools' get_postgres_versions reads files from a directory on disk, while this job
    # runs on develop and reads pkgvars/matrix files from origin/<source_branch>.
    with tempfile.TemporaryDirectory(prefix="citus-test-matrix-") as tmp_dir:
        tmp_path = Path(tmp_dir)
        (tmp_path / "pkgvars").write_text(pkgvars_text, encoding="utf-8")
        (tmp_path / "postgres-matrix.yml").write_text(matrix_text, encoding="utf-8")
        if exclude_text is not None:
            (tmp_path / "pg_exclude.yml").write_text(exclude_text, encoding="utf-8")

        for platform in platforms:
            release_pgs, nightly_pgs = get_pg_versions(platform, tmp_dir, override_version)
            pgs = nightly_pgs if channel == "community-nightlies" else release_pgs
            include.extend({"platform": platform, "pg_version": str(pg)} for pg in pgs)

    if not include:
        raise ValueError(f"Resolved test matrix is empty for {channel} ({resolved_version}).")
    return {"citus_version": resolved_version, "matrix": {"include": include}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build package install test matrix.")
    parser.add_argument("--source-branch", default="all-citus")
    parser.add_argument(
        "--channel", default="community", choices=("community", "community-nightlies")
    )
    parser.add_argument("--citus-version", default="")
    parser.add_argument("--github-output", default="")
    args = parser.parse_args(argv)

    try:
        result = build_test_matrix(
            source_branch=args.source_branch,
            channel=args.channel,
            citus_version=args.citus_version,
        )
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    matrix_json = json.dumps(result["matrix"], separators=(",", ":"))
    print(f"Resolved Citus version: {result['citus_version']}")
    print(f"Matrix entries: {len(result['matrix']['include'])}")
    write_github_output(
        {"citus_version": str(result["citus_version"]), "matrix": matrix_json},
        output_path=args.github_output or None,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
