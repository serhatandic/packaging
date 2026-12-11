#!/bin/bash

# Fixes PGDG repo URLs on Oracle Linux 9 where DNF leaves $releasever_minor empty.
# pgdg-redhat-repo >= 42.0-71 expands rhel-$releasever_major.$releasever_minor-$basearch
# to rhel-9.-x86_64 (HTTP 404) unless replaced with $releasever.

set -euo pipefail

PGDG_REPO_FILE="/etc/yum.repos.d/pgdg-redhat-all.repo"
# shellcheck disable=SC2016
BROKEN_VAR='$releasever_major.$releasever_minor'

if [ ! -f "${PGDG_REPO_FILE}" ] || ! grep -Fq "${BROKEN_VAR}" "${PGDG_REPO_FILE}"; then
    exit 0
fi

dnf_python=$(command -v /usr/libexec/platform-python || command -v python3 || true)
if [ -z "${dnf_python}" ]; then
    exit 0
fi

releasever_minor=$(
    "${dnf_python}" -c '
import dnf
b = dnf.Base()
b.conf.read()
print(b.conf.substitutions.get("releasever_minor") or "")
' 2>/dev/null || true
)

if [ -z "${releasever_minor}" ]; then
    # shellcheck disable=SC2016
    sed -i 's/\$releasever_major\.\$releasever_minor/$releasever/g' "${PGDG_REPO_FILE}"
fi
