#!/usr/bin/env python3
"""Helpers shared by packaging build and release workflows."""

import argparse
from pathlib import Path
import re
import sys

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from citus_versions import (  # noqa: E402
    parse_pkglatest,
    read_pkgvars,
    write_github_output,
)

NIGHTLY_RPM_FILE_RE = re.compile(
    r"^citus\d+(?P<beta>_beta)?_\d+-"
    r"(?P<version>\d+\.\d+\.\d+\.citus-0\.0\.(?:git|pre)\.\d{8}\.[0-9a-f]+)"
    r"\.el\d+\..+\.rpm$"
)
SKIP_RPM_MARKERS = ("-debuginfo-", "-debugsource-")


def inspect_pkgvars(pkgvars_path: Path) -> dict[str, str]:
    pkgvars = read_pkgvars(pkgvars_path)
    pkglatest = pkgvars.get("pkglatest", "").strip()
    if not pkglatest:
        raise ValueError(f"pkglatest is missing in '{pkgvars_path}'.")

    parsed = parse_pkglatest(pkglatest)

    return {
        "package_version": str(parsed["package_version"]),
        "source_tag": str(parsed["source_tag"]),
        "package_revision": str(parsed["revision"]),
        "base_version": str(parsed["base_version"]),
        "is_beta": "true" if parsed["is_beta"] else "false",
    }


def pin_nightly_ref(pkgvars_path: Path, sha: str) -> None:
    clean_sha = sha.strip()
    if not clean_sha:
        raise ValueError("Citus SHA must not be empty.")
    lines = pkgvars_path.read_text(encoding="utf-8").splitlines()
    updated: list[str] = []
    replaced = False
    for line in lines:
        if line.strip().startswith("nightlyref="):
            updated.append(f"nightlyref={clean_sha}")
            replaced = True
        else:
            updated.append(line)
    if not replaced:
        updated.append(f"nightlyref={clean_sha}")
    pkgvars_path.write_text("\n".join(updated) + "\n", encoding="utf-8")


def capture_nightly_version(packages_dir: Path) -> dict[str, str]:
    if not packages_dir.is_dir():
        raise ValueError(f"Packages directory does not exist: '{packages_dir}'")

    matches: set[tuple[str, bool]] = set()
    for path in sorted(packages_dir.rglob("*.rpm")):
        name = path.name
        if name.endswith(".src.rpm") or any(m in name for m in SKIP_RPM_MARKERS):
            continue
        match = NIGHTLY_RPM_FILE_RE.match(name)
        if not match:
            continue
        matches.add((match.group("version"), bool(match.group("beta"))))

    if not matches:
        raise ValueError(f"No nightly Citus RPM packages found under '{packages_dir}'.")
    if len(matches) > 1:
        raise ValueError(
            f"Found inconsistent nightly versions under '{packages_dir}': {sorted(matches)}"
        )

    citus_version, rpm_beta = next(iter(matches))
    return {
        "citus_version": citus_version,
        "rpm_beta": "true" if rpm_beta else "false",
    }


def _cmd_inspect_pkgvars(args: argparse.Namespace) -> int:
    outputs = inspect_pkgvars(Path(args.pkgvars))
    write_github_output(outputs, output_path=args.github_output or None)
    return 0


def _cmd_pin_nightly_ref(args: argparse.Namespace) -> int:
    pin_nightly_ref(Path(args.pkgvars), args.sha)
    return 0


def _cmd_capture_nightly_version(args: argparse.Namespace) -> int:
    outputs = capture_nightly_version(Path(args.packages_dir))
    write_github_output(outputs, output_path=args.github_output or None)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Packaging release helpers.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    inspect_cmd = subparsers.add_parser(
        "inspect-pkgvars",
        help="Read package version metadata from a pkgvars file.",
    )
    inspect_cmd.add_argument("--pkgvars", required=True)
    inspect_cmd.add_argument("--github-output", default="")
    inspect_cmd.set_defaults(handler=_cmd_inspect_pkgvars)

    pin_cmd = subparsers.add_parser(
        "pin-nightly-ref",
        help="Set nightlyref in pkgvars to a pinned Citus commit SHA.",
    )
    pin_cmd.add_argument("--pkgvars", required=True)
    pin_cmd.add_argument("--sha", required=True)
    pin_cmd.set_defaults(handler=_cmd_pin_nightly_ref)

    capture_cmd = subparsers.add_parser(
        "capture-nightly-version",
        help="Emit built nightly Citus RPM version and beta flag to GITHUB_OUTPUT.",
    )
    capture_cmd.add_argument("--packages-dir", required=True)
    capture_cmd.add_argument("--github-output", default="")
    capture_cmd.set_defaults(handler=_cmd_capture_nightly_version)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
