#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail

root="$(cd -- "$(dirname -- "$0")/../.." && pwd)"
cd "$root"
# The kiosk Pi. An ssh alias carries the right key; the bare flava@IP used
# root's default key, which the Pi refuses, so reloads silently failed.
kiosk="${PINEDA_KIOSK_SSH:-kiosk}"

if [ "${1:-}" = "--kiosk-only" ]; then
  echo "=== Reloading the kiosk ==="
  ssh -o BatchMode=yes -o ConnectTimeout=5 "$kiosk" "sudo systemctl restart pineda-kiosk.service 2>/dev/null || true" || echo "Note: kiosk restart via ssh $kiosk failed"
  exit 0
fi

echo "=== 1. Building Web Client ==="
cd "$root/web"
if command -v pnpm >/dev/null 2>&1; then
  pnpm run build
else
  corepack pnpm run build
fi

echo "=== 2. Staging core/src/pinedaview/webroot ==="
cd "$root"
dest="core/src/pinedaview/webroot"
rm -rf "$dest"
cp -r web/dist "$dest"
echo "Staged $(find "$dest" -type f | wc -l | tr -d ' ') files to $dest"

echo "=== 3. Updating /opt/pineda-web if installed ==="
if [ -d /opt/pineda-web/venv ]; then
  for p in /opt/pineda-web/venv/lib/python*/site-packages/pinedaview/webroot; do
    if [ -d "$p" ]; then
      echo "Updating $p"
      sudo rm -rf "$p"
      sudo cp -r web/dist "$p"
    fi
  done
fi

echo "=== 4. Restarting pineda-web service ==="
if systemctl is-active --quiet pineda-web.service 2>/dev/null; then
  sudo systemctl restart pineda-web.service
  echo "pineda-web.service restarted"
else
  echo "pineda-web.service not active or not installed via systemd"
fi

echo "=== 5. Reloading the kiosk ==="
ssh -o BatchMode=yes -o ConnectTimeout=5 "$kiosk" "systemctl --user restart pineda-kiosk.service 2>/dev/null || sudo systemctl restart pineda-kiosk.service 2>/dev/null || true" || echo "Note: kiosk restart via ssh $kiosk failed"

echo "=== 6. Done ==="
