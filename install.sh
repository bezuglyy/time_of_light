#!/usr/bin/env sh
set -eu

SRC_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
TARGET_DIR="/config/custom_components/time_of_light"

echo "Installing Time of Light to ${TARGET_DIR}"
rm -rf "${TARGET_DIR}"
mkdir -p /config/custom_components
cp -R "${SRC_DIR}/custom_components/time_of_light" "${TARGET_DIR}"

if command -v ha >/dev/null 2>&1; then
  ha core restart
else
  echo "The 'ha' CLI was not found. Restart Home Assistant manually."
fi
