#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Brings followers (a standby server, a kiosk running the AirPlay bridge or
# video mirror from its own venv) to this primary's commit. pineda-update runs
# it after each install run; a follower that was down catches up on the next.
#
# /etc/pineda-web/followers (or PINEDA_FOLLOWERS_FILE), one per line:
#   ssh-target   venv-path   service[,service]   [ssh-key]
#   root@10.0.0.5   /opt/pineda-web/venv           pineda-web
#   pi@10.0.0.9     /home/pi/pineda-web/venv       pineda-airplay-bridge,pineda-video-mirror  /root/.ssh/id_kiosk
#
# For each follower whose VENV/.pineda-commit isn't HEAD: build one wheel (with
# the staged web client), copy it with the lock export, and run
# pineda-follower-install.sh there. That raises its packages to the lock
# (never lowers), installs the wheel, restarts the services and rolls itself
# back if they don't come up. Non-root ssh users need passwordless sudo for
# systemctl. Exits non-zero if any follower failed; the others still update.
set -euo pipefail

REPO_DIR="${PINEDA_REPO_DIR:-$(cd -- "$(dirname -- "$0")/../.." && pwd)}"
CONF="${PINEDA_FOLLOWERS_FILE:-/etc/pineda-web/followers}"
STATE_DIR="${PINEDA_STATE_DIR:-/var/lib/pineda-web}"

log() { echo "[$(date -u +'%Y-%m-%dT%H:%M:%SZ')] pineda-followers: $*"; }

[ -f "$CONF" ] || exit 0
cd "$REPO_DIR"
commit="$(git rev-parse --short HEAD)"

UV="$(command -v uv 2>/dev/null || true)"
[ -n "$UV" ] || for c in /usr/local/bin/uv /root/.local/bin/uv; do [ -x "$c" ] && UV="$c" && break; done
[ -n "$UV" ] || { log "ERROR: uv not found"; exit 1; }

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
built=0
build() {
  [ "$built" = 1 ] && return 0
  local web="core/src/pinedaview/webroot"
  # pineda-update stages the web client and records the commit it built; if
  # that isn't HEAD (a pull by hand), build it here so the wheel matches.
  if [ "$(cat "$STATE_DIR/webroot-commit" 2>/dev/null)" != "$commit" ] || [ ! -f "$web/index.html" ]; then
    log "building web client for $commit"
    # Same fallbacks as pineda-update: systemd's PATH has no ~/.local/bin.
    if command -v pnpm >/dev/null 2>&1; then
      (cd web && pnpm run build) >/dev/null
    elif command -v corepack >/dev/null 2>&1; then
      (cd web && corepack pnpm run build) >/dev/null
    else
      (cd web && npm run build) >/dev/null
    fi
    rm -rf "$web" && cp -r web/dist "$web"
    echo "$commit" > "$STATE_DIR/webroot-commit"
  fi
  "$UV" build --quiet --project core --wheel --out-dir "$work"
  "$UV" export --quiet --project core --frozen --no-dev --no-emit-project --no-hashes -o "$work/base.txt"
  "$UV" export --quiet --project core --frozen --no-dev --no-emit-project --no-hashes --extra depth -o "$work/depth.txt"
  cp scripts/ops/lock-floors.py "$work/"
  built=1
}

failed=0
while read -r target venv services key <&3; do
  opts=(-o BatchMode=yes -o ConnectTimeout=10)
  [ -n "${key:-}" ] && opts+=(-i "$key")
  if ! have="$(ssh -n "${opts[@]}" "$target" "cat '$venv/.pineda-commit' 2>/dev/null || true")"; then
    log "WARNING: $target unreachable; it catches up on a later run"
    failed=1
    continue
  fi
  if [ "$have" = "$commit" ]; then
    log "$target already at $commit"
    continue
  fi
  log "$target: ${have:-unknown} -> $commit"
  if ! build; then
    log "ERROR: could not build the wheel for $commit; no follower updated"
    failed=1
    break
  fi
  if rdir="$(ssh -n "${opts[@]}" "$target" mktemp -d)" \
    && scp -q "${opts[@]}" "$work"/* "$target:$rdir/" \
    && ssh "${opts[@]}" "$target" bash -s -- "$rdir" "$venv" "$commit" "$services" \
      < "$REPO_DIR/scripts/ops/pineda-follower-install.sh"; then
    log "$target updated to $commit"
  else
    log "WARNING: $target update failed (see above); left on its previous install"
    failed=1
  fi
done 3< <(grep -vE '^[[:space:]]*(#|$)' "$CONF")

exit "$failed"
