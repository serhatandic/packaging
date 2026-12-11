#!/usr/bin/env python3
"""Helpers shared by packaging build and release workflows."""

import argparse
from pathlib import Path
import sys

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from citus_versions import (  # noqa: E402
    parse_pkglatest,
    read_pkgvars,
    write_github_output,
)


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


def _cmd_inspect_pkgvars(args: argparse.Namespace) -> int:
    outputs = inspect_pkgvars(Path(args.pkgvars))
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
