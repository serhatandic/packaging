"""Version and package-name helpers for Citus packaging scripts."""

from dataclasses import dataclass
from pathlib import Path
import re
import uuid

RELEASE_RE = re.compile(
    r"^(?P<v>v)?(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)"
    r"(?:(?P<sep>[_-])(?P<stage>[A-Za-z][A-Za-z0-9]*))?"
    r"(?:\.citus-(?P<revision>[1-9]\d*))?$"
)
NIGHTLY_DEB_RE = re.compile(
    r"^(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)\.citus~"
    r"(?P<infix>git|pre)\.(?P<date>\d{8})\.(?P<sha>[0-9a-f]+)-(?P<revision>\d+)$"
)
NIGHTLY_RPM_RE = re.compile(
    r"^(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)\.citus-"
    r"0\.0\.(?P<infix>git|pre)\.(?P<date>\d{8})\.(?P<sha>[0-9a-f]+)$"
)

DEB_OS_NAMES = {"ubuntu", "debian"}
RPM_OS_NAMES = {"el", "ol"}


@dataclass(frozen=True)
class CitusPackageSpec:
    base_version: str
    major: int
    minor: int
    package_version: str
    expected_citus_version: str
    git_ref: str
    is_beta: bool = False
    is_nightly: bool = False

    def package_spec(
        self,
        pg_major: str,
        os_name: str,
        os_version: str,
        channel: str = "community",
    ) -> str:
        if os_name in DEB_OS_NAMES:
            if channel == "community-nightlies" or self.is_nightly:
                name = f"postgresql-{pg_major}-citus"
            elif self.is_beta:
                name = f"postgresql-{pg_major}-citus-beta-{self.major}.{self.minor}"
            else:
                name = f"postgresql-{pg_major}-citus-{self.major}.{self.minor}"
            return f"{name}={self.package_version}"

        if os_name in RPM_OS_NAMES:
            infix = "_beta_" if self.is_beta else "_"
            return (
                f"citus{self.major}{self.minor}{infix}{pg_major}-"
                f"{self.package_version}.el{os_version}"
            )

        raise ValueError(f"Unsupported OS: {os_name}")


def parse_citus_version(
    raw_version: str,
    os_name: str,
    rpm_beta: bool = False,
) -> CitusPackageSpec:
    value = raw_version.strip()
    if os_name not in DEB_OS_NAMES and os_name not in RPM_OS_NAMES:
        raise ValueError(f"Unsupported OS: {os_name}")

    for pattern in (NIGHTLY_DEB_RE, NIGHTLY_RPM_RE):
        nightly = pattern.fullmatch(value)
        if nightly:
            return _build_nightly_spec(nightly, os_name, rpm_beta)

    release = RELEASE_RE.fullmatch(value)
    if not release or release.group("v"):
        raise ValueError(
            f"Unsupported Citus version '{raw_version}'. "
            "Expected X.Y.Z, X.Y.Z.citus-N, or a nightly package version."
        )

    major = int(release.group("major"))
    minor = int(release.group("minor"))
    patch = int(release.group("patch"))
    raw_sep = release.group("sep") or ""
    stage = release.group("stage")
    revision = release.group("revision") or "1"
    base = f"{major}.{minor}.{patch}"
    is_beta = bool(stage and "beta" in stage.lower())

    if stage:
        pkg_sep = "-" if os_name in DEB_OS_NAMES else "_"
        package_version = f"{base}{pkg_sep}{stage}.citus-{revision}"
        git_ref = f"v{base}{raw_sep}{stage}"
    else:
        package_version = f"{base}.citus-{revision}"
        git_ref = f"v{base}"

    return CitusPackageSpec(
        base_version=base,
        major=major,
        minor=minor,
        package_version=package_version,
        expected_citus_version=base,
        git_ref=git_ref,
        is_beta=is_beta,
        is_nightly=False,
    )


def _build_nightly_spec(
    match: re.Match[str],
    os_name: str,
    rpm_beta: bool,
) -> CitusPackageSpec:
    major = int(match.group("major"))
    minor = int(match.group("minor"))
    patch = int(match.group("patch"))
    base = f"{major}.{minor}.{patch}"
    suffix = f"{match.group('infix')}.{match.group('date')}.{match.group('sha')}"
    revision = match.groupdict().get("revision") or "1"

    if os_name in DEB_OS_NAMES:
        package_version = f"{base}.citus~{suffix}-{revision}"
    else:
        package_version = f"{base}.citus-0.0.{suffix}"

    return CitusPackageSpec(
        base_version=base,
        major=major,
        minor=minor,
        package_version=package_version,
        expected_citus_version=f"+{suffix}",
        git_ref="",
        is_beta=rpm_beta,
        is_nightly=True,
    )


@dataclass(frozen=True)
class CitusTag:
    tag: str
    raw_version: str
    base_version: str
    major: int
    minor: int
    patch: int
    stage: str | None

    @property
    def is_prerelease(self) -> bool:
        return self.stage is not None

    @property
    def release_tuple(self) -> tuple[int, int, int]:
        return (self.major, self.minor, self.patch)


def parse_citus_tag(tag_str: str) -> CitusTag:
    cleaned = tag_str.strip()
    match = RELEASE_RE.fullmatch(cleaned)
    if not match or not match.group("v") or match.group("revision") or match.group("sep") == "-":
        raise ValueError(
            f"Unsupported Citus tag '{tag_str}'. Expected vX.Y.Z or vX.Y.Z_beta1."
        )
    major = int(match.group("major"))
    minor = int(match.group("minor"))
    patch = int(match.group("patch"))
    return CitusTag(
        tag=cleaned,
        raw_version=cleaned[1:],
        base_version=f"{major}.{minor}.{patch}",
        major=major,
        minor=minor,
        patch=patch,
        stage=match.group("stage"),
    )


def parse_pkgvars_text(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        values[key.strip()] = val.strip().strip("'\"")
    return values


def read_pkgvars(path: Path) -> dict[str, str]:
    return parse_pkgvars_text(path.read_text(encoding="utf-8"))


def parse_pkglatest(pkglatest: str) -> dict[str, object]:
    value = pkglatest.strip()
    match = RELEASE_RE.fullmatch(value)
    if not match or match.group("v") or not match.group("revision"):
        raise ValueError(f"Unsupported pkglatest value: '{pkglatest}'")
    base = f"{int(match.group('major'))}.{int(match.group('minor'))}.{int(match.group('patch'))}"
    sep = match.group("sep") or ""
    stage = match.group("stage")
    return {
        "base_version": base,
        "revision": int(match.group("revision")),
        "source_tag": f"v{base}{sep}{stage}" if stage else f"v{base}",
        "is_beta": bool(stage and "beta" in stage.lower()),
        "package_version": value,
    }


def write_github_output(
    outputs: dict[str, str],
    output_path: str | Path | None = None,
) -> None:
    lines: list[str] = []
    for key, raw_value in outputs.items():
        value = str(raw_value)
        if "\n" in value:
            marker = f"EOF_{uuid.uuid4().hex}"
            lines.append(f"{key}<<{marker}\n{value}\n{marker}\n")
        else:
            lines.append(f"{key}={value}\n")
    content = "".join(lines)
    if output_path:
        with Path(output_path).open("a", encoding="utf-8") as handle:
            handle.write(content)
    else:
        print(content, end="")
