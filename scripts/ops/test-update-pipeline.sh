#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# test-update-pipeline.sh — Diagnostic and verification tool for the Pineda update pipeline.
set -euo pipefail

root="$(cd -- "$(dirname -- "$0")/../.." && pwd)"
cd "$root"

echo "=========================================================="
echo "   PinedaView Update Pipeline Diagnostics"
echo "=========================================================="

# 1. Local and Remote Git Status
CURRENT_BRANCH="$(git branch --show-current 2>/dev/null || echo 'unknown')"
CURRENT_COMMIT="$(git rev-parse --short HEAD 2>/dev/null || echo 'unknown')"
echo "[1/5] Git Branch: $CURRENT_BRANCH @ $CURRENT_COMMIT"

# 2. Check SSH key / GitHub reachability
echo -n "[2/5] GitHub SSH Authentication: "
if git ls-remote --exit-code origin HEAD >/dev/null 2>&1; then
  echo "OK (authorized to private repo)"
else
  echo "FAILED (deploy key or network error)"
fi

# Compare against origin/main
REMOTE_MAIN="$(git ls-remote origin refs/heads/main 2>/dev/null | cut -c1-7 || echo 'unknown')"
echo "      origin/main latest commit: $REMOTE_MAIN"

# 3. Check Systemd Units
echo -n "[3/5] Systemd Service & Timer: "
timer_status="check $(systemctl is-active pineda-update-check.timer 2>/dev/null || echo 'inactive'), install $(systemctl is-active pineda-update.timer 2>/dev/null || echo 'inactive')"
svc_status="$(systemctl is-active pineda-web.service 2>/dev/null || echo 'inactive')"
echo "Timer is '$timer_status', Server is '$svc_status'"

# 4. Check kiosk reachability
echo -n "[4/5] Kiosk (${PINEDA_KIOSK_SSH:-kiosk}): "
# ssh, not ping: ICMP is blocked from the server.
if kiosk_svc="$(ssh -o BatchMode=yes -o ConnectTimeout=3 "${PINEDA_KIOSK_SSH:-kiosk}" "systemctl is-active pineda-kiosk.service 2>/dev/null")"; then
  echo "Online (pineda-kiosk is '$kiosk_svc')"
else
  echo "Unreachable over ssh (${PINEDA_KIOSK_SSH:-kiosk}${kiosk_svc:+, pineda-kiosk is '$kiosk_svc'})"
fi

# 5. Live Update API Status
echo -n "[5/5] Current Update Status API: "
update_json="$(curl -sf --connect-timeout 2 http://127.0.0.1:8090/api/system/update 2>/dev/null || echo '')"
if [ -n "$update_json" ]; then
  state="$(echo "$update_json" | grep -o '"state":"[^"]*"' | cut -d'"' -f4 || echo 'unknown')"
  msg="$(echo "$update_json" | grep -o '"message":"[^"]*"' | cut -d'"' -f4 || echo '')"
  echo "state='$state' ($msg)"
else
  echo "unavailable"
fi

echo "=========================================================="

if [ "${1:-}" = "--run" ]; then
  echo "Triggering immediate update test..."
  sudo /usr/local/bin/pineda-update
elif [ "${1:-}" = "--check-only" ]; then
  echo "Running pre-flight check only..."
  sudo /usr/local/bin/pineda-update --check-only
else
  echo "To test the runner directly, run: $0 --check-only"
  echo "To execute a full update cycle, run: $0 --run"
fi
