#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# pineda-update.sh — Production update runner for PinedaView.
# Pulls updates from private GitHub repository, runs pre-flight safety checks,
# compiles web assets, restarts service, verifies health, and auto-rolls back on failure.
set -euo pipefail

# Configuration
if [ -n "${PINEDA_REPO_DIR:-}" ]; then
  REPO_DIR="$PINEDA_REPO_DIR"
else
  REPO_DIR="$(cd -- "$(dirname -- "$0")/../.." && pwd)"
fi

cd "$REPO_DIR"

STATE_DIR="${PINEDA_STATE_DIR:-/var/lib/pineda-web}"
TARGET_BRANCH="${PINEDA_TARGET_BRANCH:-main}"
DEPLOY_KEY="${PINEDA_DEPLOY_KEY:-/etc/pineda-web/github_deploy_key}"
STATUS_FILE="${STATE_DIR}/update_status.json"
HEALTH_URL="${PINEDA_HEALTH_URL:-http://127.0.0.1:8090/api/health}"
MIN_FREE_KB="${PINEDA_MIN_FREE_KB:-512000}" # 500 MB minimum

log() {
  echo "[$(date -u +'%Y-%m-%dT%H:%M:%SZ')] pineda-update: $*"
}

# Write status file atomically
write_status() {
  local state="$1"
  local step="${2:-}"
  local message="${3:-}"
  local err_code="${4:-}"
  local err_msg="${5:-}"
  local target_ver="${6:-}"
  local target_com="${7:-}"
  local now
  now="$(date -u +'%Y-%m-%dT%H:%M:%SZ')"

  mkdir -p "$STATE_DIR"
  local tmp_file="${STATUS_FILE}.tmp.$$"
  cat > "$tmp_file" <<JSON
{
  "state": "$state",
  "step": "$step",
  "message": "$message",
  "error_code": "$err_code",
  "error_message": "$err_msg",
  "current_version": "${CURRENT_VERSION:-unknown}",
  "current_commit": "${CURRENT_COMMIT:-unknown}",
  "target_version": "$target_ver",
  "target_commit": "$target_com",
  "last_checked_at": "$now",
  "updated_at": "$now"
}
JSON
  mv -f "$tmp_file" "$STATUS_FILE"
}

# Determine current version and commit
CURRENT_COMMIT="$(git rev-parse --short HEAD 2>/dev/null || echo 'unknown')"
CURRENT_VERSION="1.0.0"
if [ -f "core/pyproject.toml" ]; then
  CURRENT_VERSION="$(grep -m1 '^version' core/pyproject.toml | cut -d'"' -f2 2>/dev/null || echo '1.0.0')"
fi

# Configure SSH for private GitHub repo
GIT_SSH_OPTS="-F /dev/null -o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new"
if [ -f "$DEPLOY_KEY" ]; then
  export GIT_SSH_COMMAND="ssh -i $DEPLOY_KEY $GIT_SSH_OPTS"
else
  export GIT_SSH_COMMAND="ssh $GIT_SSH_OPTS"
fi

# One run at a time: a check finishing mid-install would overwrite the
# install's status. A check that finds an install running just skips.
LOCK_FILE="${PINEDA_UPDATE_LOCK:-/run/pineda-update.lock}"
exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  if [ "${1:-}" = "--check-only" ]; then
    log "Another update run is in progress; skipping check."
    exit 0
  fi
  log "Waiting for the running update check to finish..."
  flock 9
fi

# ==============================================================================
# 1. Pre-flight Safety Checks
# ==============================================================================
log "Starting pre-flight checks on branch '$TARGET_BRANCH'..."
write_status "checking" "preflight" "Running pre-flight checks..." "" "" "" ""

# Check 1: Disk space
FREE_KB=$(df -k "$REPO_DIR" | awk 'NR==2 {print $4}')
if [ "$FREE_KB" -lt "$MIN_FREE_KB" ]; then
  log "ERROR: Insufficient disk space ($FREE_KB KB free, need $MIN_FREE_KB KB)"
  write_status "failed" "preflight" "Storage low" "ERR_DISK_SPACE" "Device requires at least 500 MB free space to update" "" ""
  exit 1
fi

# Check 2: Internet / GitHub connectivity
if ! curl -sf --connect-timeout 6 -o /dev/null https://github.com 2>/dev/null; then
  log "ERROR: Cannot reach github.com"
  write_status "failed" "preflight" "No internet connection" "ERR_NETWORK_UNREACHABLE" "Could not connect to github.com" "" ""
  exit 1
fi

# Check 3: Private GitHub Deploy Key / Git Auth
if ! git ls-remote --exit-code origin HEAD >/dev/null 2>&1; then
  log "ERROR: GitHub authentication failed"
  write_status "failed" "preflight" "GitHub authentication failed" "ERR_AUTH_REJECTED" "GitHub rejected the deploy key. Verify repository read permissions." "" ""
  exit 1
fi

# Check 4: Working tree cleanliness (only required when applying updates)
if [ "${1:-}" != "--check-only" ] && [ -n "$(git status --porcelain 2>/dev/null)" ]; then
  log "ERROR: Working tree is dirty"
  write_status "failed" "preflight" "Local changes detected" "ERR_DIRTY_TREE" "Uncommitted local changes exist in repository. Stash or commit before updating." "" ""
  exit 1
fi

# ==============================================================================
# 1b. Keep yt-dlp current (music videos)
# ==============================================================================
# YouTube changes often break older yt-dlp releases, and music videos then
# fail to fetch. Every install run (nightly or on demand) brings it up to
# date, even when PinedaView itself has nothing new. It runs as a fresh
# process per fetch, so no restart is needed. Never fatal.
PINEDA_VENV="${PINEDA_VENV:-/opt/pineda-web/venv}"
refresh_ytdlp() {
  local py="$PINEDA_VENV/bin/python"
  [ -x "$py" ] || return 0
  "$py" -c 'import yt_dlp' >/dev/null 2>&1 || return 0
  local before after
  before="$("$py" -m yt_dlp --version 2>/dev/null || echo '?')"
  if "$py" -m pip --version >/dev/null 2>&1; then
    "$py" -m pip install --quiet --upgrade yt-dlp || { log "WARNING: yt-dlp upgrade failed"; return 0; }
  elif command -v uv >/dev/null 2>&1; then
    uv pip install --quiet --python "$py" --upgrade yt-dlp || { log "WARNING: yt-dlp upgrade failed"; return 0; }
  else
    log "WARNING: no pip or uv for $PINEDA_VENV; yt-dlp left at $before"
    return 0
  fi
  after="$("$py" -m yt_dlp --version 2>/dev/null || echo '?')"
  if [ "$before" != "$after" ]; then
    log "yt-dlp updated: $before -> $after"
  fi
}
if [ "${1:-}" != "--check-only" ]; then
  refresh_ytdlp
fi

# uv exports the locked versions and installs them, pip or no pip in the venv.
# systemd's PATH has /usr/local/bin; ~/.local/bin is a user install.
UV="$(command -v uv 2>/dev/null || true)"
[ -n "$UV" ] || for c in /usr/local/bin/uv /root/.local/bin/uv; do [ -x "$c" ] && UV="$c" && break; done

# Bring the venv's dependencies up to core/uv.lock. Extras are synced only where
# they're already installed (depth = rembg, ~1 GB model); yt-dlp stays with
# refresh_ytdlp, which keeps it newer than the lock on purpose.
DEPS_BACKUP=""
sync_deps() {
  local py="$PINEDA_VENV/bin/python" req extras=()
  [ -x "$py" ] || return 0
  if [ -z "$UV" ]; then
    log "WARNING: uv not found; dependencies left as they are"
    return 0
  fi
  "$py" -c 'import importlib.metadata as m; m.version("rembg")' >/dev/null 2>&1 && extras+=(--extra depth)
  DEPS_BACKUP="$(mktemp)"
  "$UV" pip freeze --python "$py" --exclude-editable > "$DEPS_BACKUP" 2>/dev/null || { DEPS_BACKUP=""; return 1; }
  req="$(mktemp)"
  "$UV" export --project core --frozen --no-dev --no-emit-project --no-hashes --quiet \
    "${extras[@]}" -o "$req" || { rm -f "$req"; return 1; }
  # Upgrade only: a package already installed is raised to at least its locked
  # version, never lowered (hand-installed fixes stay); a missing one gets the
  # locked version. yt-dlp is left to refresh_ytdlp.
  "$py" -I "$REPO_DIR/scripts/ops/lock-floors.py" "$req" || { rm -f "$req"; return 1; }
  "$UV" pip install --quiet --python "$py" -r "$req" || { rm -f "$req"; return 1; }
  rm -f "$req"
  log "Dependencies at or above core/uv.lock${extras:+ (${extras[*]})}"
}

# Copy the source package over the installed one (no rebuild/reinstall).
# The package was renamed pineda_web -> pinedaview (distribution pineda-web
# -> pinedaview). When the checkout's name isn't installed yet but the other
# one is (the first update after the rename, or a rollback across it),
# install the project properly once instead: a copy would leave the console
# scripts pointing at the old name.
copy_package() {
  local name p site installed=""
  if [ -d core/src/pinedaview ]; then name=pinedaview; else name=pineda_web; fi
  for site in "$PINEDA_VENV"/lib/python*/site-packages; do
    [ -d "$site" ] || continue
    if [ -d "$site/$name" ]; then
      installed=1
      log "Updating package files in $site/$name"
      cp -r "core/src/$name"/* "$site/$name/" 2>/dev/null || true
    fi
  done
  [ -n "$installed" ] && return 0
  for p in "$PINEDA_VENV"/lib/python*/site-packages/pinedaview "$PINEDA_VENV"/lib/python*/site-packages/pineda_web; do
    [ -d "$p" ] || continue
    if [ -z "$UV" ]; then
      log "WARNING: package renamed but uv not found; $p left as it is"
      return 0
    fi
    log "Package is $name in this checkout but $(basename "$p") is installed: reinstalling"
    "$UV" pip uninstall --quiet --python "$PINEDA_VENV/bin/python" pineda-web pinedaview 2>/dev/null || true
    "$UV" pip install --quiet --python "$PINEDA_VENV/bin/python" --no-deps ./core \
      || log "ERROR: could not install ./core into $PINEDA_VENV"
    return 0
  done
}

# Install this repo's scripts/ops/pineda-update.sh over the running copy (the
# systemd units run /usr/local/bin/pineda-update) when they differ. A rename,
# never an in-place write: bash reads a script as it runs, and the running
# copy keeps its old inode. Only when running as that installed copy, and only
# a version that passes bash -n.
self_install() {
  local target="${PINEDA_UPDATE_BIN:-/usr/local/bin/pineda-update}"
  local new="$REPO_DIR/scripts/ops/pineda-update.sh" tmp
  [ -f "$new" ] && [ -f "$target" ] || return 0
  [ "$(readlink -f "$0")" = "$(readlink -f "$target")" ] || return 0
  cmp -s "$new" "$target" && return 0
  if ! bash -n "$new"; then
    log "WARNING: new updater fails bash -n; keeping the installed one"
    return 0
  fi
  if tmp="$(mktemp "$target.new.XXXXXX")" && cp "$new" "$tmp" && chmod 755 "$tmp" && mv -f "$tmp" "$target"; then
    log "Installed updater from $(git -C "$REPO_DIR" rev-parse --short HEAD) to $target"
  else
    rm -f "${tmp:-}"
    log "WARNING: could not install the new updater to $target"
  fi
}

# Bring the standby / kiosk venvs listed in /etc/pineda-web/followers to this
# commit (scripts/ops/pineda-push-followers.sh). Never fails the primary's update.
push_followers() {
  [ -f "$REPO_DIR/scripts/ops/pineda-push-followers.sh" ] || return 0
  PINEDA_REPO_DIR="$REPO_DIR" PINEDA_STATE_DIR="$STATE_DIR" \
    bash "$REPO_DIR/scripts/ops/pineda-push-followers.sh" \
    || log "WARNING: a follower did not update; it retries on the next install run"
}

# Back to ROLLBACK_COMMIT: code, web build, package files, dependencies.
rollback() {
  log "Rolling back to $ROLLBACK_COMMIT..."
  cd "$REPO_DIR"
  git reset --hard "$ROLLBACK_COMMIT"
  cd "$REPO_DIR/web"
  if command -v pnpm >/dev/null 2>&1; then
    pnpm run build || true
  elif command -v corepack >/dev/null 2>&1; then
    corepack pnpm run build || true
  fi
  cd "$REPO_DIR"
  rm -rf "$dest"
  cp -r web/dist "$dest" 2>/dev/null || true
  git rev-parse --short HEAD > "$STATE_DIR/webroot-commit" 2>/dev/null || true
  copy_package
  if [ -n "$DEPS_BACKUP" ] && [ -s "$DEPS_BACKUP" ]; then
    "$UV" pip install --quiet --python "$PINEDA_VENV/bin/python" -r "$DEPS_BACKUP" \
      || log "WARNING: could not restore dependencies from $DEPS_BACKUP"
  fi
  if command -v systemctl >/dev/null 2>&1 && systemctl is-active --quiet pineda-web.service 2>/dev/null; then
    systemctl restart pineda-web.service || true
  fi
}

# ==============================================================================
# 2. Check for Updates
# ==============================================================================
log "Fetching updates from origin/$TARGET_BRANCH..."
git fetch origin "$TARGET_BRANCH"

REMOTE_COMMIT="$(git rev-parse --short "origin/$TARGET_BRANCH" 2>/dev/null || echo '')"
if [ -z "$REMOTE_COMMIT" ]; then
  log "ERROR: Remote branch 'origin/$TARGET_BRANCH' not found"
  write_status "failed" "fetch" "Branch not found" "ERR_BRANCH_NOT_FOUND" "Remote branch origin/$TARGET_BRANCH could not be found" "" ""
  exit 1
fi

if [ "$CURRENT_COMMIT" = "$REMOTE_COMMIT" ]; then
  log "Already up to date at commit $CURRENT_COMMIT."
  write_status "idle" "done" "Display is up to date" "" "" "$CURRENT_VERSION" "$CURRENT_COMMIT"
  # Also catches an installed updater that drifted from the repo.
  if [ "${1:-}" != "--check-only" ]; then
    self_install
    push_followers
  fi
  exit 0
fi

# If invoked with --check-only, stop here
if [ "${1:-}" = "--check-only" ]; then
  log "Update available: $CURRENT_COMMIT -> $REMOTE_COMMIT"
  write_status "idle" "available" "Update available ($REMOTE_COMMIT)" "" "" "$CURRENT_VERSION" "$REMOTE_COMMIT"
  exit 0
fi

# ==============================================================================
# 3. Apply Update
# ==============================================================================
ROLLBACK_COMMIT="$CURRENT_COMMIT"
log "Updating from $ROLLBACK_COMMIT to $REMOTE_COMMIT..."
write_status "updating" "fetching" "Downloading update..." "" "" "" "$REMOTE_COMMIT"

# Switch and reset working tree to target commit
git checkout -B "$TARGET_BRANCH" "origin/$TARGET_BRANCH"

TARGET_VERSION="$CURRENT_VERSION"
if [ -f "core/pyproject.toml" ]; then
  TARGET_VERSION="$(grep -m1 '^version' core/pyproject.toml | cut -d'"' -f2 2>/dev/null || echo "$CURRENT_VERSION")"
fi

# ==============================================================================
# 4. Compile Web Assets
# ==============================================================================
log "Building web client..."
write_status "updating" "building_web" "Compiling display assets..." "" "" "$TARGET_VERSION" "$REMOTE_COMMIT"

build_ok=1
cd "$REPO_DIR/web"
if command -v pnpm >/dev/null 2>&1; then
  pnpm run build || build_ok=0
elif command -v corepack >/dev/null 2>&1; then
  corepack pnpm run build || build_ok=0
else
  npm run build || build_ok=0
fi

if [ "$build_ok" -ne 1 ]; then
  log "ERROR: Web build failed. Rolling back to $ROLLBACK_COMMIT..."
  cd "$REPO_DIR"
  git reset --hard "$ROLLBACK_COMMIT"
  write_status "failed" "building_web" "Build failed" "ERR_BUILD_FAILED" "Display assets failed to compile. Reverted to previous stable version." "$CURRENT_VERSION" "$ROLLBACK_COMMIT"
  exit 1
fi

# Stage webroot into python package
cd "$REPO_DIR"
dest="core/src/pinedaview/webroot"
rm -rf "$dest"
cp -r web/dist "$dest"
git rev-parse --short HEAD > "$STATE_DIR/webroot-commit" 2>/dev/null || true

copy_package

log "Syncing dependencies with core/uv.lock..."
write_status "updating" "installing_deps" "Updating dependencies..." "" "" "$TARGET_VERSION" "$REMOTE_COMMIT"
if ! sync_deps; then
  log "ERROR: Dependency install failed."
  rollback
  write_status "failed" "installing_deps" "Dependency update failed" "ERR_DEPS_FAILED" "Could not install the update's dependencies. Reverted to previous stable version." "$CURRENT_VERSION" "$ROLLBACK_COMMIT"
  exit 1
fi

# ==============================================================================
# 5. Service Restart & Health Verification
# ==============================================================================
log "Restarting pineda-web.service..."
write_status "updating" "restarting" "Restarting display service..." "" "" "$TARGET_VERSION" "$REMOTE_COMMIT"

if command -v systemctl >/dev/null 2>&1 && systemctl is-active --quiet pineda-web.service 2>/dev/null; then
  systemctl restart pineda-web.service || true
fi

# Verify health
log "Verifying server health at $HEALTH_URL..."
healthy=0
for _ in $(seq 1 30); do
  if curl -sf -m 2 "$HEALTH_URL" >/dev/null 2>&1; then
    healthy=1
    break
  fi
  sleep 1
done

if [ "$healthy" -eq 1 ]; then
  log "Update successful! New version: $TARGET_VERSION ($REMOTE_COMMIT)"
  write_status "success" "done" "Updated successfully" "" "" "$TARGET_VERSION" "$REMOTE_COMMIT"
  self_install
  
  # Trigger kiosk reload if kiosk control is available
  if [ -f "$REPO_DIR/scripts/ops/deploy-local-and-kiosk.sh" ]; then
    bash "$REPO_DIR/scripts/ops/deploy-local-and-kiosk.sh" --kiosk-only || log "WARNING: kiosk reload failed"
  fi
  push_followers
  exit 0
else
  log "ERROR: Health check failed after update."
  rollback

  write_status "failed" "restarting" "Server failed to start" "ERR_HEALTHCHECK_TIMEOUT" "Server startup health check failed. Reverted to previous release." "$CURRENT_VERSION" "$ROLLBACK_COMMIT"
  exit 1
fi
