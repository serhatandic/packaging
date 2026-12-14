#!/bin/bash

# Installs PostgreSQL and Citus packages on a Debian/Ubuntu system.
#
# Note: need to run this as root
#
# Usage: install_package.sh <pg_major_version> <citus_package_spec>
# Example: install_package.sh 18 postgresql-18-citus-15.0=15.0.0.citus-2

set -euo pipefail

if [ "$#" -ne 2 ]; then
    echo "Error: some arguments are missing." >&2
    echo "Usage: $0 <pg_major_version> <citus_package_spec>" >&2
    exit 1
fi

PG_MAJOR_VERSION="$1"
CITUS_PACKAGE_SPEC="$2"
CITUS_CHANNEL="${CITUS_CHANNEL:-community}"
CITUS_INSTALL_RETRIES="${CITUS_INSTALL_RETRIES:-1}"
CITUS_INSTALL_RETRY_DELAY="${CITUS_INSTALL_RETRY_DELAY:-30}"

export DEBIAN_FRONTEND=noninteractive

## install postgres

echo "Installing PostgreSQL ${PG_MAJOR_VERSION} ..."

if [ ! -f /etc/apt/sources.list.d/pgdg.list ]; then
    apt-get -y update
    apt-get -y install curl ca-certificates

    PGDG_KEY="/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc"
    PGDG_KEY_URL="https://www.postgresql.org/media/keys/ACCC4CF8.asc"
    install -d /usr/share/postgresql-common/pgdg
    curl -o "${PGDG_KEY}" --fail "${PGDG_KEY_URL}"
    # shellcheck source=/dev/null
    . /etc/os-release
    PGDG_LINE="deb [signed-by=${PGDG_KEY}] https://apt.postgresql.org/pub/repos/apt"
    echo "${PGDG_LINE} ${VERSION_CODENAME}-pgdg main" > /etc/apt/sources.list.d/pgdg.list
    apt-get -y update
fi

apt-get -y install "postgresql-${PG_MAJOR_VERSION}"

## install citus

echo "Installing Citus (${CITUS_PACKAGE_SPEC}) ..."

if [ -f "${CITUS_PACKAGE_SPEC}" ]; then
    apt-get -y install "${CITUS_PACKAGE_SPEC}"
    echo "PostgreSQL and local Citus package installed successfully."
    exit 0
fi

curl --fail "https://install.citusdata.com/${CITUS_CHANNEL}/deb.sh" > add-citus-repo.sh
bash add-citus-repo.sh

attempt=1
while true; do
    if [ "${attempt}" -gt 1 ]; then
        apt-get -y update
    fi
    if apt-get -y install "${CITUS_PACKAGE_SPEC}"; then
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
