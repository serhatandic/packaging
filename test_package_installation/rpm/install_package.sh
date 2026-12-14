#!/bin/bash

# Installs PostgreSQL and Citus packages on an EL/OL (RPM-based) system.
#
# Note: need to run this as root
#
# Usage: install_package.sh <pg_major_version> <citus_package_spec> <os_version>
# Example: install_package.sh 18 citus150_18-15.0.0.citus-2.el9 9

set -euo pipefail

if [ "$#" -ne 3 ]; then
    echo "Error: some arguments are missing." >&2
    echo "Usage: $0 <pg_major_version> <citus_package_spec> <os_version>" >&2
    exit 1
fi

PG_MAJOR_VERSION="$1"
CITUS_PACKAGE_SPEC="$2"
OS_VERSION="$3"
CITUS_CHANNEL="${CITUS_CHANNEL:-community}"
CITUS_INSTALL_RETRIES="${CITUS_INSTALL_RETRIES:-1}"
CITUS_INSTALL_RETRY_DELAY="${CITUS_INSTALL_RETRY_DELAY:-30}"

## install postgres

echo "Installing PostgreSQL ${PG_MAJOR_VERSION} ..."

if [ ! -f /etc/yum.repos.d/pgdg-redhat-all.repo ]; then
    yum -y update

    PGDG_BASE="https://download.postgresql.org/pub/repos/yum/reporpms"
    PGDG_RPM="${PGDG_BASE}/EL-${OS_VERSION}-x86_64/pgdg-redhat-repo-latest.noarch.rpm"
    yum install -y "${PGDG_RPM}"
    bash /fix_ol9_pgdg_repo.sh

    # disable the built-in PostgreSQL module where present
    yum -qy module disable postgresql || true
fi

yum install -y "postgresql${PG_MAJOR_VERSION}-server"

## install citus

echo "Installing Citus (${CITUS_PACKAGE_SPEC}) ..."

if [ -f "${CITUS_PACKAGE_SPEC}" ]; then
    yum install -y --nogpgcheck "${CITUS_PACKAGE_SPEC}"
    echo "PostgreSQL and local Citus package installed successfully."
    exit 0
fi

curl --fail "https://install.citusdata.com/${CITUS_CHANNEL}/rpm.sh" > add-citus-repo.sh
bash add-citus-repo.sh

attempt=1
while true; do
    if [ "${attempt}" -gt 1 ]; then
        yum clean expire-cache
    fi
    if yum install -y "${CITUS_PACKAGE_SPEC}"; then
        break
    fi
    if [ "${attempt}" -ge "${CITUS_INSTALL_RETRIES}" ]; then
        echo "Error: failed to install ${CITUS_PACKAGE_SPEC} after ${attempt} attempts." >&2
        exit 1
    fi
    echo "Package not indexed yet (attempt ${attempt}/${CITUS_INSTALL_RETRIES}); retrying..."
    sleep "${CITUS_INSTALL_RETRY_DELAY}"
    attempt=$((attempt + 1))
done

echo "PostgreSQL and Citus packages installed successfully."
