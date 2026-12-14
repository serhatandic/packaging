"""Version and package-name helpers for Citus packaging scripts."""

from dataclasses import dataclass
import re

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
