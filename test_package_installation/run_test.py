#!/usr/bin/env python3
"""Docker-based package installation tester for Citus packages."""

import argparse
import os
from pathlib import Path
import shlex
import subprocess
import sys
from typing import Optional

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from citus_versions import parse_citus_version  # noqa: E402

# Force line-buffered stdout so print() output appears in order
# with subprocess output in non-TTY environments like CI.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)


def pull_docker_image(image_name: str) -> bool:
    print(f"Pulling Docker image: {image_name}")
    try:
        result = subprocess.run(
            ["docker", "pull", image_name], stdout=sys.stdout, stderr=sys.stdout
        )
        if result.returncode == 0:
            print(f"Successfully pulled image: {image_name}")
            return True
        print(f"Error pulling image: {image_name}", file=sys.stderr)
        return False
    except Exception as exc:
        print(f"Error during image pull: {exc}", file=sys.stderr)
        return False


def start_container(image_name: str) -> Optional[str]:
    print(f"Starting container from image: {image_name}")
    try:
        result = subprocess.run(
            ["docker", "run", "-d", image_name, "sleep", "infinity"],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            container_id = result.stdout.strip()
            print(f"Container started with ID: {container_id}")
            return container_id
        print(f"Error starting container: {result.stderr}", file=sys.stderr)
        return None
    except Exception as exc:
        print(f"Error during container start: {exc}", file=sys.stderr)
        return None


def copy_into_container(
    container_id: str, local_path: str, container_path: str
) -> bool:
    print(f"Copying {local_path} to container {container_id}:{container_path}")
    try:
        result = subprocess.run(
            ["docker", "cp", local_path, f"{container_id}:{container_path}"],
            stdout=sys.stdout,
            stderr=sys.stdout,
        )
        if result.returncode == 0:
            print(f"Successfully copied {local_path} to container")
            return True
        print("Error copying file into container.", file=sys.stderr)
        return False
    except Exception as exc:
        print(f"Error during file copy: {exc}", file=sys.stderr)
        return False


def run_command_in_container(
    container_id: str,
    command: str,
    env_vars: Optional[dict[str, str]] = None,
) -> bool:
    print(f"Executing command in container {container_id}")
    docker_cmd = ["docker", "exec"]
    for key, value in (env_vars or {}).items():
        docker_cmd.extend(["-e", f"{key}={value}"])
    docker_cmd.extend([container_id, "bash", "-c", command])

    try:
        result = subprocess.run(docker_cmd, stdout=sys.stdout, stderr=sys.stdout)
        return result.returncode == 0
    except Exception as exc:
        print(f"Error during command execution: {exc}", file=sys.stderr)
        return False


def build_test_run(
    os_name: str,
    os_version: str,
    pg_major_version: str,
    citus_version: str,
    *,
    channel: str = "community",
    retry_attempts: int = 1,
    retry_delay: int = 30,
    smoke_only: bool = False,
    rpm_beta: bool = False,
    citus_git_ref: str = "",
) -> dict[str, object]:
    spec = parse_citus_version(citus_version, os_name, rpm_beta=rpm_beta)
    pkg_spec = spec.package_spec(pg_major_version, os_name, os_version, channel=channel)
    git_ref = citus_git_ref.strip() or spec.git_ref
    if not smoke_only and not git_ref:
        raise ValueError(
            "Full nightly install tests require --citus-git-ref "
            "(a full 40-character commit SHA or branch/tag ref), "
            "or pass --smoke-only true."
        )

    q_pg = shlex.quote(pg_major_version)
    q_pkg = shlex.quote(pkg_spec)
    q_expected = shlex.quote(spec.expected_citus_version)

    if os_name in ("ubuntu", "debian"):
        os_dir = "deb"
        install_cmd = f"bash /install_package.sh {q_pg} {q_pkg}"
        pg_bin = f"/usr/lib/postgresql/{pg_major_version}/bin"
        image_name = f"{os_name}:{os_version}"
        extra_scripts: list[str] = []
    elif os_name in ("el", "ol"):
        os_dir = "rpm"
        install_cmd = (
            f"bash /install_package.sh {q_pg} {q_pkg} {shlex.quote(os_version)}"
        )
        pg_bin = f"/usr/pgsql-{pg_major_version}/bin"
        image_name = (
            f"almalinux:{os_version}"
            if os_name == "el"
            else f"oraclelinux:{os_version}"
        )
        extra_scripts = ["rpm/fix_ol9_pgdg_repo.sh"]
    else:
        raise ValueError(f"Unsupported OS: {os_name}")

    scripts = [f"{os_dir}/install_package.sh", *extra_scripts, "common/test_basics.sh"]
    commands = [
        install_cmd,
        f"bash /test_basics.sh {q_pg} {q_expected} {shlex.quote(pg_bin)}",
    ]
    if not smoke_only:
        scripts.extend(
            [f"{os_dir}/install_regression_test_deps.sh", "common/run_multi_schedule.sh"]
        )
        commands.extend(
            [
                f"bash /install_regression_test_deps.sh {q_pg} {shlex.quote(spec.base_version)}",
                f"bash /run_multi_schedule.sh {shlex.quote(pg_bin)}",
            ]
        )

    return {
        "image_name": image_name,
        "package_spec": pkg_spec,
        "expected_citus_version": spec.expected_citus_version,
        "git_ref": git_ref,
        "scripts": scripts,
        "commands": commands,
        "env": {
            "CITUS_CHANNEL": channel,
            "CITUS_INSTALL_RETRIES": str(max(1, retry_attempts)),
            "CITUS_INSTALL_RETRY_DELAY": str(max(0, retry_delay)),
            "CITUS_GIT_REF": git_ref,
            "CITUS_SMOKE_ONLY": "true" if smoke_only else "false",
        },
    }


def main(
    os_name: str,
    os_version: str,
    pg_major_version: str,
    citus_full_version: str,
    *,
    channel: str = "community",
    retry_attempts: int = 1,
    retry_delay: int = 30,
    smoke_only: bool = False,
    rpm_beta: bool = False,
    citus_git_ref: str = "",
) -> None:
    try:
        run = build_test_run(
            os_name,
            os_version,
            pg_major_version,
            citus_full_version,
            channel=channel,
            retry_attempts=retry_attempts,
            retry_delay=retry_delay,
            smoke_only=smoke_only,
            rpm_beta=rpm_beta,
            citus_git_ref=citus_git_ref,
        )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)

    image_name = str(run["image_name"])
    if not pull_docker_image(image_name):
        print("Failed to pull Docker image. Exiting.", file=sys.stderr)
        sys.exit(1)

    container_id = start_container(image_name)
    if not container_id:
        print("Failed to start Docker container. Exiting.", file=sys.stderr)
        sys.exit(1)

    try:
        script_dir = os.path.dirname(os.path.abspath(__file__))
        for rel_path in run["scripts"]:
            script_path = os.path.join(script_dir, rel_path)
            if not copy_into_container(container_id, script_path, "/"):
                print(f"Failed to copy {rel_path} into container. Exiting.", file=sys.stderr)
                sys.exit(1)

        for command in run["commands"]:
            print(f"Running {command} in container...")
            if not run_command_in_container(container_id, command, run["env"]):
                print(f"Failed to execute {command} in container. Exiting.", file=sys.stderr)
                sys.exit(1)
    finally:
        print(f"Removing container {container_id}")
        try:
            subprocess.run(
                ["docker", "rm", "-f", container_id],
                stdout=sys.stdout,
                stderr=sys.stdout,
            )
        except Exception as exc:
            print(f"Error removing container: {exc}", file=sys.stderr)


def parse_bool_flag(value: str) -> bool:
    lowered = value.strip().lower()
    if lowered in ("true", "1", "yes"):
        return True
    if lowered in ("false", "0", "no", ""):
        return False
    raise argparse.ArgumentTypeError(f"Expected true or false, got: {value}")


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Test Citus packages in Docker.")
    parser.add_argument("platform", help="Target OS in <os>/<version> form (e.g. el/9)")
    parser.add_argument("pg_major_version", help="PostgreSQL major version (e.g. 18)")
    parser.add_argument("citus_version", help="Citus version or exact package version")
    parser.add_argument(
        "--channel", default="community", choices=("community", "community-nightlies")
    )
    parser.add_argument("--retry-attempts", type=int, default=1)
    parser.add_argument("--retry-delay", type=int, default=30)
    parser.add_argument(
        "--smoke-only", nargs="?", const=True, default=False, type=parse_bool_flag
    )
    parser.add_argument(
        "--rpm-beta", nargs="?", const=True, default=False, type=parse_bool_flag
    )
    parser.add_argument("--citus-git-ref", default="")
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = parse_args()
    if "/" not in args.platform:
        print("Platform must be in <os>/<version> format (e.g. el/9).", file=sys.stderr)
        sys.exit(1)
    os_name, os_version = args.platform.split("/", 1)
    if not args.pg_major_version.isdigit():
        print("PostgreSQL major version must be a number (e.g. 18).", file=sys.stderr)
        sys.exit(1)

    main(
        os_name=os_name,
        os_version=os_version,
        pg_major_version=args.pg_major_version,
        citus_full_version=args.citus_version,
        channel=args.channel,
        retry_attempts=args.retry_attempts,
        retry_delay=args.retry_delay,
        smoke_only=args.smoke_only,
        rpm_beta=args.rpm_beta,
        citus_git_ref=args.citus_git_ref,
    )
