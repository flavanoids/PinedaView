#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# pineda-web setup: install, uninstall or check a pineda-web server, and add
# the optional kiosk and auto-update pieces. Guided when run with no
# arguments; every question also has a flag, so it scripts cleanly.
#
#   scripts/install.sh                      # guided menu
#   scripts/install.sh install [--method docker|service|package|pipx|dev]
#   scripts/install.sh uninstall [--purge]
#   scripts/install.sh status
#   scripts/install.sh kiosk  [--url URL] [--user NAME]
#   scripts/install.sh updater
#   scripts/install.sh help
#
# Without a checkout (once releases are published):
#   curl -sSL https://raw.githubusercontent.com/flavanoids/PinedaView/main/scripts/install.sh | bash
#
# Full guide: docs/INSTALL.md. Nothing here deletes data unless you pass
# --purge (or type "delete" when asked).

if [ -z "${BASH_VERSION:-}" ]; then
  echo "This installer needs bash: run it as  bash $0  (or pipe it to bash)." >&2
  exit 1
fi
set -euo pipefail

GH_REPO="${PINEDA_GH_REPO:-flavanoids/PinedaView}"
IMAGE_REMOTE="ghcr.io/flavanoids/pinedaview:latest"
IMAGE_LOCAL="pineda-web:local"
PREFIX=/opt/pineda-web
VENV="$PREFIX/venv"
ETC=/etc/pineda-web
STATE=/var/lib/pineda-web
UNIT_DIR=/etc/systemd/system
METHOD_FILE="$PREFIX/.install-method"
HEALTH_PATH="/api/health"

# ── options ──────────────────────────────────────────────────────────────────
CMD=""
METHOD=""
DOCKER_DIR="${HOME:-/root}/pineda-web"
PORT=8090
PKG_FILE=""
EXTRAS=""
GUARD=""        # yes|no|"" (ask)
USER_UNIT=""    # yes|no|"" (ask; pipx only)
KIOSK_URL=""
KIOSK_USER=""
PURGE=0
FORCE=0
YES=0
DRY_RUN=0

# A checkout is the directory above scripts/, when this file lives in one.
REPO=""
if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "${BASH_SOURCE[0]}" ]; then
  here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
  [ -f "$here/core/pyproject.toml" ] && REPO="$here"
fi

LOG="$(mktemp -t pineda-setup.XXXXXX.log)"

# ── output ───────────────────────────────────────────────────────────────────
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
  B=$'\e[1m' D=$'\e[2m' R=$'\e[31m' G=$'\e[32m' Y=$'\e[33m' C=$'\e[36m' N=$'\e[0m'
else
  B="" D="" R="" G="" Y="" C="" N=""
fi
say() { printf '%s\n' "$*"; }
info() { printf '%s\n' "${D}$*${N}"; }
ok() { printf '  %s✓%s %s\n' "$G" "$N" "$*"; }
warn() { printf '  %s!%s %s\n' "$Y" "$N" "$*" >&2; }
die() {
  printf '\n%s✗ %s%s\n' "$R" "$*" "$N" >&2
  exit 1
}
title() { printf '\n%s%s%s\n' "$B" "$*" "$N"; }
STEP=0
STEPS=0
step() {
  STEP=$((STEP + 1))
  printf '\n%s[%d/%d]%s %s%s%s\n' "$C" "$STEP" "$STEPS" "$N" "$B" "$*" "$N"
}

BANNERED=0
banner() {
  [ "$BANNERED" -eq 1 ] && return 0
  BANNERED=1
  printf '%s' "$B"
  cat <<'EOF'
  ┌──────────────────────────────────────────┐
  │  pineda-web setup                        │
  │  ambient dashboards for spare screens    │
  └──────────────────────────────────────────┘
EOF
  printf '%s' "$N"
  [ "$DRY_RUN" -eq 1 ] && say "  ${Y}dry run: commands are printed, nothing changes${N}"
  return 0
}

# ── input (works under `curl | bash` by reading the terminal) ────────────────
TTY=/dev/tty
can_ask() { [ "$YES" -eq 0 ] && { true <"$TTY"; } 2>/dev/null; }

# ask_yn "Question" y|n   → 0 for yes
ask_yn() {
  local q="$1" def="$2" hint ans
  if ! can_ask; then [ "$def" = y ]; return; fi
  if [ "$def" = y ]; then hint="Y/n"; else hint="y/N"; fi
  while true; do
    printf '%s?%s %s [%s] ' "$C" "$N" "$q" "$hint" >"$TTY"
    read -r ans <"$TTY" || ans=""
    case "${ans:-$def}" in
      y | Y | yes) return 0 ;;
      n | N | no) return 1 ;;
    esac
  done
}

# ask_text "Question" default  → prints the answer
ask_text() {
  local q="$1" def="$2" ans
  if ! can_ask; then printf '%s' "$def"; return; fi
  if [ -n "$def" ]; then
    printf '%s?%s %s %s[%s]%s ' "$C" "$N" "$q" "$D" "$def" "$N" >"$TTY"
  else
    printf '%s?%s %s: ' "$C" "$N" "$q" >"$TTY"
  fi
  read -r ans <"$TTY" || ans=""
  printf '%s' "${ans:-$def}"
}

# choose "Question" default_index "label|note" ...  → prints the chosen index
choose() {
  local q="$1" def="$2" i=1 ans label note
  shift 2
  if ! can_ask; then printf '%s' "$def"; return; fi
  printf '%s?%s %s\n' "$C" "$N" "$q" >"$TTY"
  for opt in "$@"; do
    label="${opt%%|*}" note="${opt#*|}"
    [ "$note" = "$opt" ] && note=""
    printf '   %s%d)%s %-22s %s%s%s\n' "$B" "$i" "$N" "$label" "$D" "$note" "$N" >"$TTY"
    i=$((i + 1))
  done
  while true; do
    printf '   choose [%s]: ' "$def" >"$TTY"
    read -r ans <"$TTY" || ans=""
    ans="${ans:-$def}"
    if [[ "$ans" =~ ^[0-9]+$ ]] && [ "$ans" -ge 1 ] && [ "$ans" -le $# ]; then
      printf '%s' "$ans"
      return
    fi
  done
}

# ── running things ───────────────────────────────────────────────────────────
have() { command -v "$1" >/dev/null 2>&1; }
is_root() { [ "$(id -u)" -eq 0 ]; }
as_root() {
  if is_root; then "$@"; else sudo "$@"; fi
}
need_sudo() {
  is_root && return 0
  have sudo || die "This step needs root. Re-run as root or install sudo."
  [ "$DRY_RUN" -eq 1 ] && return 0
  info "  some steps need root; sudo may ask for your password"
  sudo -v || die "sudo was refused."
}

# run "what it does" command args...  — output goes to the log; failures show it.
run() {
  local what="$1"
  shift
  if [ "$DRY_RUN" -eq 1 ]; then
    local shown="$*"
    if [ "${1:-}" = as_root ]; then
      if is_root; then shown="${shown#as_root }"; else shown="sudo ${shown#as_root }"; fi
    fi
    printf '  %s+%s %s\n' "$D" "$N" "$shown"
    return 0
  fi
  # On a terminal, show the step while it runs, then overwrite it with the result.
  [ -t 1 ] && printf '  %s…%s %s' "$D" "$N" "$what"
  if "$@" >>"$LOG" 2>&1; then
    printf '\r  %s✓%s %s\n' "$G" "$N" "$what"
  else
    printf '\r  %s✗%s %s\n' "$R" "$N" "$what"
    tail -n 20 "$LOG" | sed 's/^/      /' >&2
    die "Failed: $what  (full log: $LOG)"
  fi
}

# put_file MODE DEST  < content   (as root)
put_file() {
  local mode="$1" dest="$2" tmp
  tmp="$(mktemp)"
  cat >"$tmp"
  run "Write $dest" as_root install -D -m "$mode" "$tmp" "$dest"
  rm -f "$tmp"
}

has_systemd() { have systemctl && [ -d /run/systemd/system ]; }
sysd() {
  if has_systemd; then
    run "systemctl $*" as_root systemctl "$@"
  else
    warn "no systemd here: skipped 'systemctl $*'"
  fi
}

wait_healthy() {
  local url="http://127.0.0.1:${1:-8090}$HEALTH_PATH" i
  [ "$DRY_RUN" -eq 1 ] && { printf '  %s+%s wait for %s\n' "$D" "$N" "$url"; return 0; }
  [ -t 1 ] && printf '  %s…%s waiting for %s' "$D" "$N" "$url"
  for i in $(seq 1 60); do
    if curl -sf -m 2 "$url" >/dev/null 2>&1; then
      printf '\r  %s✓%s server answered after %ss            \n' "$G" "$N" "$i"
      return 0
    fi
    sleep 1
  done
  printf '\r  %s!%s server did not answer within 60 s          \n' "$Y" "$N"
  return 1
}

lan_ip() {
  local ip=""
  have hostname && ip="$(hostname -I 2>/dev/null | awk '{print $1}')"
  [ -n "$ip" ] || ip="$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<NF;i++) if($i=="src"){print $(i+1); exit}}')"
  printf '%s' "${ip:-<this-host>}"
}

# ── what's installed ─────────────────────────────────────────────────────────
DET_PKG="" DET_SERVICE="" DET_DOCKER="" DET_DOCKER_DIR="" DET_PIPX="" DET_USER_UNIT=""
DET_UPDATER="" DET_KIOSK="" DET_GUARD=""

unit_exists() { [ -f "$UNIT_DIR/$1" ] || [ -f "/lib/systemd/system/$1" ] || [ -f "/usr/lib/systemd/system/$1" ]; }

detect() {
  DET_PKG="" DET_SERVICE="" DET_DOCKER="" DET_DOCKER_DIR="" DET_PIPX="" DET_USER_UNIT=""
  DET_UPDATER="" DET_KIOSK="" DET_GUARD=""
  if have dpkg-query && dpkg-query -W -f='${Status}' pineda-web 2>/dev/null | grep -q "install ok installed"; then
    DET_PKG="deb $(dpkg-query -W -f='${Version}' pineda-web)"
  elif have rpm && rpm -q pineda-web >/dev/null 2>&1; then
    DET_PKG="rpm $(rpm -q --qf '%{VERSION}' pineda-web)"
  fi
  if [ -f "$METHOD_FILE" ] && [ -z "$DET_PKG" ]; then
    DET_SERVICE="$(cat "$METHOD_FILE" 2>/dev/null || echo service)"
  fi
  if have docker && docker info >/dev/null 2>&1; then
    if [ -n "$(docker ps -aq --filter name='^pineda-web$' 2>/dev/null)" ]; then
      DET_DOCKER="$(docker inspect -f '{{.State.Status}} ({{.Config.Image}})' pineda-web 2>/dev/null)"
      DET_DOCKER_DIR="$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' pineda-web 2>/dev/null || true)"
    fi
  fi
  if have pipx && pipx list --short 2>/dev/null | grep -qE '^(pinedaview|pineda-web) '; then
    DET_PIPX="$(pipx list --short 2>/dev/null | awk '$1=="pinedaview"||$1=="pineda-web"{print $2}' || true)"
  fi
  [ -f "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/pineda-web.service" ] && DET_USER_UNIT=1
  unit_exists pineda-update.timer && DET_UPDATER=1
  unit_exists pineda-kiosk.service && DET_KIOSK=1
  unit_exists pineda-web-guard.service && DET_GUARD=1
  return 0
}

anything_installed() {
  [ -n "$DET_PKG$DET_SERVICE$DET_DOCKER$DET_PIPX" ]
}

health_line() {
  local body
  body="$(curl -sf -m 2 "http://127.0.0.1:${1:-8090}$HEALTH_PATH" 2>/dev/null || true)"
  if [ -n "$body" ]; then
    printf '%sanswering%s (version %s)' "$G" "$N" \
      "$(printf '%s' "$body" | sed -n 's/.*"app_version" *: *"\([^"]*\)".*/\1/p')"
  else
    printf '%snot answering on :%s%s' "$Y" "${1:-8090}" "$N"
  fi
}

cmd_status() {
  detect
  title "pineda-web on $(hostname 2>/dev/null || echo this machine)"
  row() { printf '  %-16s %s\n' "$1" "${2:-${D}—${N}}"; }
  row "Package" "$DET_PKG"
  row "System service" "${DET_SERVICE:+$DET_SERVICE ($VENV)}"
  row "Docker" "$DET_DOCKER${DET_DOCKER_DIR:+ in $DET_DOCKER_DIR}"
  row "pipx" "${DET_PIPX:+$DET_PIPX${DET_USER_UNIT:+, user service}}"
  row "LAN guard" "${DET_GUARD:+installed$(has_systemd && printf ', %s' "$(systemctl is-active pineda-web-guard 2>/dev/null)")}"
  row "Auto-updater" "${DET_UPDATER:+installed$(has_systemd && printf ', timer %s' "$(systemctl is-active pineda-update.timer 2>/dev/null)")}"
  row "Kiosk" "${DET_KIOSK:+installed$(has_systemd && printf ', %s' "$(systemctl is-active pineda-kiosk 2>/dev/null)")}"
  row "Server" "$(health_line "$PORT")"
  if ! anything_installed; then
    say ""
    if [ -n "$DET_KIOSK$DET_UPDATER" ]; then
      say "  No server on this machine (a kiosk can show one running elsewhere)."
    else
      say "  Nothing installed yet. Start with:  ${B}$0 install${N}"
    fi
  fi
  return 0
}

# ── shared install pieces ────────────────────────────────────────────────────
need_repo() {
  [ -n "$REPO" ] && return 0
  die "The '$1' method builds from a checkout. Clone the repo and run scripts/install.sh from it:
    git clone https://github.com/$GH_REPO && cd PinedaView && scripts/install.sh"
}

python_ok() {
  have python3 && python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null
}

webroot_built() { [ -f "$REPO/core/src/pinedaview/webroot/index.html" ]; }

pnpm_cmd() {
  if have pnpm; then
    pnpm "$@"
  elif have corepack; then
    corepack pnpm "$@"
  else
    return 127
  fi
}

# The Python package serves the web client from core/src/pinedaview/webroot.
build_web() {
  if webroot_built && ! ask_yn "A built web client is already staged. Rebuild it?" n; then
    ok "Using the staged web client"
    return 0
  fi
  have node || die "Building the web client needs Node.js 20+ (or use --method docker)."
  have pnpm || have corepack || die "Building the web client needs pnpm (corepack enable) or Docker."
  run "Install web dependencies" pnpm_cmd --dir "$REPO" install --frozen-lockfile
  run "Build the web client" pnpm_cmd --dir "$REPO" --filter @pineda-web/client build
  run "Stage it into the Python package" bash -c "rm -rf '$REPO/core/src/pinedaview/webroot' && cp -r '$REPO/web/dist' '$REPO/core/src/pinedaview/webroot'"
}

pick_extras() {
  [ -n "$EXTRAS" ] && return 0
  local picked=()
  ask_yn "Add music videos while music plays? (yt-dlp; needs ffmpeg)" n && picked+=(videos)
  ask_yn "Add Photo Clock depth cutouts? (downloads ~1 GB on first use)" n && picked+=(depth)
  EXTRAS="$(IFS=,; printf '%s' "${picked[*]:-}")"
}

core_spec() {
  if [ -n "$EXTRAS" ]; then printf '%s/core[%s]' "$REPO" "$EXTRAS"; else printf '%s/core' "$REPO"; fi
}

# ── install: Docker ──────────────────────────────────────────────────────────
install_docker() {
  have docker || die "Docker isn't installed. See https://docs.docker.com/engine/install/"
  docker compose version >/dev/null 2>&1 || die "Docker Compose v2 is missing (the 'docker compose' plugin)."
  [ -n "$DET_DOCKER" ] && die "A pineda-web container already exists. Uninstall it first, or update with: docker compose pull && docker compose up -d"
  DOCKER_DIR="$(ask_text "Folder for the compose file, photos and config" "$DOCKER_DIR")"
  PORT="$(ask_text "Port to serve on" "$PORT")"
  local image="$IMAGE_REMOTE" build=0
  if [ -n "$REPO" ]; then
    local pick
    pick="$(choose "Which image?" 1 "Build from this checkout|matches the code you have" "Pull the published image|$IMAGE_REMOTE")"
    [ "$pick" = 1 ] && build=1 image="$IMAGE_LOCAL"
  fi
  title "Plan"
  say "  • $([ $build = 1 ] && echo "build $IMAGE_LOCAL from $REPO" || echo "pull $IMAGE_REMOTE")"
  say "  • compose project in $DOCKER_DIR (data in ./data, config in ./config)"
  say "  • serve on port $PORT, restart unless stopped"
  ask_yn "Go ahead?" y || die "Cancelled."

  STEPS=3
  step "Image"
  if [ $build = 1 ]; then
    run "Build $IMAGE_LOCAL (a few minutes the first time)" docker build -t "$IMAGE_LOCAL" "$REPO"
  else
    run "Pull $IMAGE_REMOTE" docker pull "$IMAGE_REMOTE"
  fi
  step "Compose project"
  run "Create $DOCKER_DIR" mkdir -p "$DOCKER_DIR/data" "$DOCKER_DIR/config"
  # The image runs as uid 10001; bind-mounted folders must be writable by it.
  if [ "$(stat -c %u "$DOCKER_DIR/data" 2>/dev/null || echo 0)" != 10001 ]; then
    need_sudo
    run "Hand data/ and config/ to the container user (uid 10001)" \
      as_root chown -R 10001:10001 "$DOCKER_DIR/data" "$DOCKER_DIR/config"
  fi
  if [ "$DRY_RUN" -eq 1 ]; then
    info "  + write $DOCKER_DIR/docker-compose.yml and .env (PINEDA_IMAGE=$image, PINEDA_PORT=$PORT)"
  else
    if [ -n "$REPO" ]; then
      cp "$REPO/docker-compose.yml" "$DOCKER_DIR/docker-compose.yml"
    else
      curl -sSLf -o "$DOCKER_DIR/docker-compose.yml" \
        "https://raw.githubusercontent.com/$GH_REPO/main/docker-compose.yml" || die "Couldn't download docker-compose.yml"
    fi
    printf 'PINEDA_IMAGE=%s\nPINEDA_PORT=%s\n' "$image" "$PORT" >"$DOCKER_DIR/.env"
    ok "Wrote docker-compose.yml and .env"
  fi
  step "Start"
  run "docker compose up -d" docker compose --project-directory "$DOCKER_DIR" -f "$DOCKER_DIR/docker-compose.yml" up -d
  wait_healthy "$PORT" || warn "Check: docker logs pineda-web"
  done_box "docker compose --project-directory $DOCKER_DIR logs -f" "docker logs -f pineda-web"
}

# ── install: system service (same layout as the .deb) ────────────────────────
install_service() {
  need_repo service
  [ -n "$DET_PKG" ] && die "The pineda-web package ($DET_PKG) is installed; it already runs the service. Upgrade the package instead, or uninstall it first."
  [ -n "$DET_SERVICE" ] && die "The system service is already installed. Re-running would overwrite $VENV; uninstall first (data is kept) or update with the auto-updater."
  has_systemd || warn "No systemd on this machine: files are installed but nothing starts on boot."
  python_ok || die "Needs Python 3.11 or newer (python3)."
  python3 -c 'import venv, ensurepip' 2>/dev/null || have uv \
    || die "Python can't create virtualenvs. On Debian/Raspberry Pi OS: sudo apt install python3-venv"
  pick_extras
  if [ -z "$GUARD" ]; then
    if have nft && ask_yn "Keep :8090 on the LAN with the nftables guard? (recommended)" y; then GUARD=yes; else GUARD=no; fi
  fi
  [ "$GUARD" = yes ] && ! have nft && die "The LAN guard needs nftables (sudo apt install nftables), or pass --no-guard."

  title "Plan"
  say "  • a 'pineda' system user; data in $STATE, config in $ETC/config.toml"
  say "  • a virtualenv at $VENV with pineda-web${EXTRAS:+ [$EXTRAS]} from $REPO/core"
  say "  • /usr/bin/pineda-web and pineda-web.service (systemd, starts on boot)"
  [ "$GUARD" = yes ] && say "  • pineda-web-guard: :8090 answers the LAN and localhost only"
  say "  • polkit rule so the phone menu's restart buttons work"
  ask_yn "Go ahead?" y || die "Cancelled."
  need_sudo

  STEPS=5
  step "Web client"
  build_web
  step "Python environment"
  if python3 -c 'import venv, ensurepip' 2>/dev/null; then
    run "Create $VENV" as_root python3 -m venv "$VENV"
    run "Update pip" as_root "$VENV/bin/pip" install --quiet --upgrade pip wheel
    run "Install pineda-web${EXTRAS:+ [$EXTRAS]}" as_root "$VENV/bin/pip" install --quiet "$(core_spec)"
  else
    run "Create $VENV" as_root uv venv --python python3 "$VENV"
    run "Install pineda-web${EXTRAS:+ [$EXTRAS]}" as_root uv pip install --python "$VENV/bin/python" "$(core_spec)"
  fi
  step "Account, folders and config"
  if ! getent passwd pineda >/dev/null 2>&1; then
    run "Create the 'pineda' system user" as_root useradd --system --home-dir "$STATE" --shell /usr/sbin/nologin --comment "pineda-web" pineda
  else
    ok "User 'pineda' exists"
  fi
  run "Create $STATE" as_root install -d -m 750 -o pineda -g pineda "$STATE" "$STATE/photos" "$STATE/cards"
  if [ -f "$ETC/config.toml" ]; then
    ok "Keeping the existing $ETC/config.toml"
  else
    run "Write $ETC/config.toml" as_root install -D -m 644 "$REPO/core/config.example.toml" "$ETC/config.toml"
  fi
  step "Service files"
  run "Install /usr/bin/pineda-web" as_root install -m 755 "$REPO/packaging/deb/pineda-web.wrapper" /usr/bin/pineda-web
  run "Install pineda-web.service" as_root install -m 644 "$REPO/packaging/server/pineda-web.service" "$UNIT_DIR/pineda-web.service"
  if [ -d /etc/polkit-1/rules.d ]; then
    run "Install the restart-button polkit rule" as_root install -m 644 "$REPO/packaging/server/pineda-restart.rules" /etc/polkit-1/rules.d/49-pineda-web.rules
  fi
  if [ "$GUARD" = yes ]; then
    run "Install the LAN guard" as_root install -D -m 644 "$REPO/packaging/server/pineda-web-guard.nft" "$ETC/guard.nft"
    run "Install pineda-web-guard.service" as_root install -m 644 "$REPO/packaging/server/pineda-web-guard.service" "$UNIT_DIR/pineda-web-guard.service"
  fi
  printf 'service %s\n' "$(date +%F)" | put_file 644 "$METHOD_FILE"
  step "Start"
  sysd daemon-reload
  [ "$GUARD" = yes ] && sysd enable --now pineda-web-guard.service
  sysd enable --now pineda-web.service
  if has_systemd; then wait_healthy 8090 || warn "Check: journalctl -u pineda-web -n 50"; fi
  done_box "journalctl -u pineda-web -f"
  offer_updater
}

# The latest release's asset whose name ends in $1 (prints its URL).
release_asset_url() {
  curl -sSL "https://api.github.com/repos/$GH_REPO/releases/latest" 2>/dev/null \
    | sed -n 's/.*"browser_download_url" *: *"\([^"]*\)".*/\1/p' | grep -m1 -- "$1\$"
}

# ── install: .deb / .rpm ─────────────────────────────────────────────────────
install_package() {
  [ -n "$DET_PKG" ] && die "pineda-web is already installed as a package ($DET_PKG)."
  local kind arch f
  if have apt-get || have dpkg; then kind=deb; elif have dnf || have rpm; then kind=rpm; else
    die "No apt/dpkg or dnf/rpm here. Use --method docker or --method pipx."
  fi
  if [ -z "$PKG_FILE" ] && [ -n "$REPO" ]; then
    f="$(ls -t "$REPO"/dist/*."$kind" 2>/dev/null | head -1 || true)"
    if [ -n "$f" ] && ask_yn "Install $f ?" y; then PKG_FILE="$f"; fi
  fi
  if [ -z "$PKG_FILE" ]; then
    case "$(uname -m)" in
      x86_64) arch=$([ $kind = deb ] && echo amd64 || echo x86_64) ;;
      aarch64) arch=$([ $kind = deb ] && echo arm64 || echo aarch64) ;;
      *) die "No package for $(uname -m). Use --method pipx." ;;
    esac
    local suffix url
    # rpm names carry a release number (pineda-web-1.2.0-1.x86_64.rpm): match the end.
    if [ $kind = deb ]; then suffix="_${arch}.deb"; else suffix=".${arch}.rpm"; fi
    url="$(release_asset_url "$suffix")" \
      || die "No *$suffix in the latest release. Build one (scripts/dev/build-package.sh) and pass --file, or pick another method."
    f="${url##*/}"
    PKG_FILE="$(mktemp -d)/$f"
    run "Download $f" curl -sSLf -o "$PKG_FILE" "$url"
  fi
  title "Plan"
  say "  • install $(basename "$PKG_FILE") with the system package manager"
  say "  • it creates the 'pineda' user, the service, the LAN guard and $ETC/config.toml"
  ask_yn "Go ahead?" y || die "Cancelled."
  need_sudo
  STEPS=2
  step "Install"
  if [ $kind = deb ]; then
    run "apt install $(basename "$PKG_FILE")" as_root apt-get install -y "$(realpath "$PKG_FILE")"
  else
    run "dnf install $(basename "$PKG_FILE")" as_root dnf install -y "$(realpath "$PKG_FILE")"
  fi
  step "Start"
  sysd enable --now pineda-web.service
  if has_systemd; then wait_healthy 8090 || warn "Check: journalctl -u pineda-web -n 50"; fi
  done_box "journalctl -u pineda-web -f"
  offer_updater
}

# ── install: pipx (current user, no root) ────────────────────────────────────
install_pipx() {
  have pipx || die "pipx isn't installed. On Debian/Ubuntu: sudo apt install pipx"
  [ -n "$DET_PIPX" ] && die "pinedaview is already installed with pipx. Upgrade: pipx upgrade pinedaview"
  local data="${XDG_DATA_HOME:-$HOME/.local/share}/pineda-web"
  [ -n "$REPO" ] || info "  no checkout: installing the wheel from the latest release"
  [ -n "$REPO" ] && pick_extras
  if [ -z "$USER_UNIT" ]; then
    if has_systemd && ask_yn "Run it as a user service that starts at boot?" y; then USER_UNIT=yes; else USER_UNIT=no; fi
  fi
  title "Plan"
  say "  • pipx install pinedaview${EXTRAS:+ [$EXTRAS]} for $(id -un) (no root)"
  say "  • data in $data"
  [ "$USER_UNIT" = yes ] && say "  • a systemd user service, kept running after logout (loginctl enable-linger)"
  ask_yn "Go ahead?" y || die "Cancelled."
  STEPS=3
  step "Web client"
  if [ -n "$REPO" ]; then build_web; else ok "Bundled in the release wheel"; fi
  step "Install"
  if [ -n "$REPO" ]; then
    run "pipx install $(core_spec)" pipx install "$(core_spec)"
  else
    local whl
    whl="$(release_asset_url ".whl")" || die "No wheel in the latest release. Use another method."
    run "pipx install ${whl##*/}" pipx install "$whl"
  fi
  step "Run"
  run "Create $data" mkdir -p "$data/photos" "$data/cards"
  if [ "$USER_UNIT" = yes ]; then
    local unit="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/pineda-web.service"
    if [ "$DRY_RUN" -eq 1 ]; then
      info "  + write $unit"
    else
      mkdir -p "$(dirname "$unit")"
      cat >"$unit" <<EOF
# Installed by pineda-web scripts/install.sh (pipx method)
[Unit]
Description=pineda-web dashboard server (user)
After=network-online.target

[Service]
Environment=PINEDA_STATE_DIR=$data
Environment=PINEDA_PHOTOS_DIR=$data/photos
Environment=PINEDA_CARDS_DIR=$data/cards
Environment=PINEDA_API__DB_PATH=$data/pineda.db
ExecStart=$HOME/.local/bin/pineda-web serve
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
EOF
      ok "Wrote $unit"
    fi
    run "systemctl --user enable --now pineda-web" systemctl --user enable --now pineda-web.service
    run "Keep it running after logout" loginctl enable-linger "$(id -un)"
    wait_healthy 8090 || warn "Check: journalctl --user -u pineda-web -n 50"
    done_box "journalctl --user -u pineda-web -f"
  else
    say ""
    say "  Start it whenever you like:"
    say "    ${B}PINEDA_STATE_DIR=$data pineda-web serve${N}"
  fi
}

# ── install: development checkout ────────────────────────────────────────────
install_dev() {
  need_repo dev
  have uv || die "Development uses uv: https://docs.astral.sh/uv/getting-started/installation/"
  STEPS=3
  step "Web dependencies"
  run "pnpm install" pnpm_cmd --dir "$REPO" install --frozen-lockfile
  step "Python environment"
  run "uv sync (core + dev tools)" uv sync --project "$REPO/core"
  step "Bundle the client once"
  run "Build and stage the web client" sh "$REPO/scripts/dev/stage-web.sh"
  title "Ready"
  say "  Server:         ${B}uv run --project core pineda-web serve${N}"
  say "  Client (HMR):   ${B}pnpm dev${N}   (in a second terminal)"
  say "  Whole gate:     ${B}pnpm check${N}"
}

done_box() {
  local url
  url="http://$(lan_ip):$PORT"
  if [ "$DRY_RUN" -eq 1 ]; then title "${Y}Dry run finished: nothing changed.${N}"; return 0; fi
  title "${G}Installed.${N}"
  say "  Open ${B}$url${N} on any screen to run the setup wizard."
  say "  Logs:      $1"
  [ -n "${2:-}" ] && say "             $2"
  say "  Status:    $0 status"
  say "  Remove:    $0 uninstall   (keeps your photos and settings)"
}

cmd_install() {
  banner
  detect
  if anything_installed; then
    warn "Already here: ${DET_PKG:+package $DET_PKG }${DET_SERVICE:+service }${DET_DOCKER:+docker }${DET_PIPX:+pipx}"
    [ "$FORCE" -eq 1 ] || ask_yn "Install another copy anyway? (two copies can't both use :8090)" n || {
      say "  Nothing changed. See: $0 status"
      return 0
    }
  fi
  if [ -z "$METHOD" ]; then
    local d="" s="" p="" x="" pick
    have docker || d=" (Docker not installed)"
    [ -n "$REPO" ] || s=" (needs a checkout)"
    have apt-get || have dnf || p=" (no apt/dnf)"
    have pipx || x=" (pipx not installed)"
    pick="$(choose "How should pineda-web run?" 1 \
      "Docker|isolated, easiest to update and remove$d" \
      "System service|systemd + virtualenv, same layout as the .deb; good on a Pi$s" \
      "Package (.deb/.rpm)|from a release or a file you built$p" \
      "pipx|just for your user, no root$x" \
      "Development|work on the code: uv + pnpm, hot reload$s")"
    METHOD="$(printf 'docker\nservice\npackage\npipx\ndev' | sed -n "${pick}p")"
  fi
  case "$METHOD" in
    docker) install_docker ;;
    service | native) install_service ;;
    package | deb | rpm) install_package ;;
    pipx) install_pipx ;;
    dev | source) install_dev ;;
    *) die "Unknown method '$METHOD' (docker, service, package, pipx, dev)" ;;
  esac
}

# ── add-on: auto-updater (server built from a git checkout) ──────────────────
offer_updater() {
  [ -n "$REPO" ] && [ -d "$REPO/.git" ] && has_systemd || return 0
  [ -n "$DET_UPDATER" ] && return 0
  say ""
  ask_yn "Also install the auto-updater (nightly install of origin/main from this checkout)?" n || return 0
  cmd_updater
}

cmd_updater() {
  need_repo updater
  [ -d "$REPO/.git" ] || die "The updater pulls with git; $REPO isn't a git checkout."
  has_systemd || die "The updater runs from systemd timers."
  title "Auto-updater"
  say "  • pineda-update checks origin/main every 5 min and installs nightly at 03:30"
  say "  • it pulls in $REPO, rebuilds, restarts and rolls back if health fails"
  say "  • the Settings sheet's Check / Install buttons drive the same units"
  ask_yn "Go ahead?" y || die "Cancelled."
  need_sudo
  STEPS=2
  step "Files"
  run "Install /usr/local/bin/pineda-update" as_root install -m 755 "$REPO/scripts/ops/pineda-update.sh" /usr/local/bin/pineda-update
  local u
  for u in pineda-update.service pineda-update.timer pineda-update-check.service pineda-update-check.timer; do
    run "Install $u" as_root install -m 644 "$REPO/packaging/server/$u" "$UNIT_DIR/$u"
  done
  run "Allow the pineda user to start it" as_root install -m 440 "$REPO/packaging/server/pineda-update.sudoers" /etc/sudoers.d/pineda-update
  if [ -f /etc/default/pineda-update ]; then
    ok "Keeping /etc/default/pineda-update"
  else
    printf 'PINEDA_REPO_DIR=%s\n' "$REPO" | put_file 644 /etc/default/pineda-update
  fi
  step "Timers"
  sysd daemon-reload
  sysd enable --now pineda-update.timer pineda-update-check.timer
  ok "Diagnose any time with: scripts/ops/test-update-pipeline.sh"
}

# ── add-on: kiosk (this device shows the dashboard full-screen) ──────────────
cmd_kiosk() {
  need_repo kiosk
  banner
  has_systemd || die "The kiosk runs as a systemd service."
  have cage || die "The kiosk needs the cage compositor: sudo apt install cage"
  local chromium=""
  for c in /usr/lib/chromium/chromium /usr/lib/chromium-browser/chromium-browser /usr/bin/chromium /usr/bin/chromium-browser; do
    [ -x "$c" ] && { chromium="$c"; break; }
  done
  [ -n "$chromium" ] || die "Chromium isn't installed: sudo apt install chromium"
  have wlr-randr || warn "wlr-randr is missing: turning the screen won't work (sudo apt install wlr-randr)"
  detect
  if [ -n "$DET_KIOSK" ] && [ "$FORCE" -eq 0 ] && ! ask_yn "pineda-kiosk.service exists. Replace it?" n; then
    die "Cancelled (pass --force to replace it unattended)."
  fi
  if [ -d "$UNIT_DIR/pineda-kiosk.service.d" ]; then
    warn "Drop-ins in $UNIT_DIR/pineda-kiosk.service.d override this unit (failover sets its own URL):"
    ls "$UNIT_DIR/pineda-kiosk.service.d" | sed 's/^/      /' >&2
  fi

  local def_user="${SUDO_USER:-$(id -un)}"
  [ "$def_user" = root ] && def_user="$(getent passwd 1000 | cut -d: -f1 || true)"
  KIOSK_USER="${KIOSK_USER:-$(ask_text "Account that runs the display" "${def_user:-pi}")}"
  getent passwd "$KIOSK_USER" >/dev/null || die "No user '$KIOSK_USER' on this device."
  local uid
  uid="$(id -u "$KIOSK_USER")"
  KIOSK_URL="${KIOSK_URL:-$(ask_text "Dashboard URL (use a LAN name or IP, not localhost)" "http://$(hostname).local:8090/")}"
  case "$KIOSK_URL" in *localhost* | *127.0.0.1*)
    [ -f "$UNIT_DIR/pineda-kiosk.service.d/failover.conf" ] \
      || warn "QR codes on the screen are built from this URL; phones can't reach localhost." ;;
  esac
  local url="$KIOSK_URL"
  case "$url" in *\?*) url="$url&pi=1" ;; *) url="${url%/}/?pi=1" ;; esac
  local base="${KIOSK_URL%%\?*}"
  base="${base%/}"

  title "Plan"
  say "  • pineda-kiosk.service on tty1 as $KIOSK_USER (uid $uid): cage + $chromium"
  say "  • loads $url once $base answers"
  say "  • /usr/local/bin/pineda-kiosk-launch restores the saved screen direction"
  ask_yn "Go ahead?" y || die "Cancelled."
  need_sudo
  STEPS=2
  step "Files"
  run "Install /usr/local/bin/pineda-kiosk-launch" as_root install -m 755 "$REPO/packaging/kiosk/pineda-kiosk-launch.sh" /usr/local/bin/pineda-kiosk-launch
  local url_sed base_sed
  url_sed="$(printf '%s' "$url" | sed 's/[&|\\]/\\&/g')"
  base_sed="$(printf '%s' "$base" | sed 's/[&|\\]/\\&/g')"
  sed -e "s|^User=.*|User=$KIOSK_USER|" \
    -e "s|^Group=.*|Group=$(id -gn "$KIOSK_USER")|" \
    -e "s|XDG_RUNTIME_DIR=/run/user/[0-9]*|XDG_RUNTIME_DIR=/run/user/$uid|" \
    -e "s|curl -sf http://localhost:8090/|curl -sf $base_sed/api/health|" \
    -e "s|/usr/lib/chromium/chromium|$chromium|" \
    -e "s|http://CHANGE-ME.local:8090/?pi=1|$url_sed|" \
    "$REPO/packaging/kiosk/pineda-kiosk.service" | put_file 644 "$UNIT_DIR/pineda-kiosk.service"
  if [ -d /etc/polkit-1/rules.d ] && [ ! -f /etc/polkit-1/rules.d/49-pineda-web.rules ]; then
    run "Install the restart-button polkit rule" as_root install -m 644 "$REPO/packaging/server/pineda-restart.rules" /etc/polkit-1/rules.d/49-pineda-web.rules
  fi
  step "Start"
  sysd daemon-reload
  sysd enable --now pineda-kiosk.service
  if [ "$DRY_RUN" -eq 1 ]; then title "${Y}Dry run finished: nothing changed.${N}"; return 0; fi
  title "${G}Kiosk installed.${N}"
  say "  Logs:  journalctl -u pineda-kiosk -f"
  say "  Server on another machine? Set up its restart buttons: docs/OPERATIONS.md#split-host-control"
  say "  Two servers? Add failover: scripts/ops/install-kiosk-failover.sh"
}

# ── uninstall ────────────────────────────────────────────────────────────────
# rm_paths "what" path...  — removes only paths that exist
rm_paths() {
  local what="$1" p found=()
  shift
  for p in "$@"; do [ -e "$p" ] || [ -L "$p" ] && found+=("$p"); done
  [ ${#found[@]} -eq 0 ] && return 0
  run "Remove $what" as_root rm -rf "${found[@]}"
}

stop_units() {
  has_systemd || return 0
  local u
  for u in "$@"; do
    if systemctl list-unit-files "$u" --no-legend 2>/dev/null | grep -q .; then
      run "Stop and disable $u" as_root systemctl disable --now "$u"
    fi
  done
}

remove_user() {
  if getent passwd pineda >/dev/null 2>&1; then
    run "Remove the 'pineda' user" as_root userdel pineda
  fi
}

du_h() { du -sh "$1" 2>/dev/null | cut -f1; }

confirm_purge() {
  [ "$PURGE" -eq 1 ] && return 0
  say ""
  say "  Your data: $*"
  ask_yn "Also delete it? (photos, database, settings, secrets)" n || return 1
  can_ask || return 1
  local typed
  typed="$(ask_text "Type 'delete' to confirm" "")"
  [ "$typed" = delete ] && PURGE=1 && return 0
  say "  Not confirmed: data kept."
  return 1
}

uninstall_docker() {
  local dir="${DET_DOCKER_DIR:-}"
  title "Docker: pineda-web"
  if [ -n "$dir" ] && [ -f "$dir/docker-compose.yml" ]; then
    run "docker compose down" docker compose --project-directory "$dir" -f "$dir/docker-compose.yml" down
  else
    run "Remove the container" docker rm -f pineda-web
  fi
  if ask_yn "Remove the pineda-web images too?" y; then
    local imgs
    imgs="$(docker images --format '{{.Repository}}:{{.Tag}}' | grep -E '(^|/)pineda-web:' || true)"
    if [ -n "$imgs" ]; then
      # shellcheck disable=SC2086 # one image per word
      run "Remove images" docker rmi $imgs
    fi
  fi
  if [ -n "$dir" ] && confirm_purge "$dir/data ($(du_h "$dir/data")), $dir/config"; then
    rm_paths "$dir/data and $dir/config" "$dir/data" "$dir/config"
    rm_paths "the compose files" "$dir/docker-compose.yml" "$dir/.env"
    rmdir "$dir" 2>/dev/null || true
  fi
}

uninstall_package() {
  title "Package: pineda-web ($DET_PKG)"
  need_sudo
  local purge_data=0
  confirm_purge "$STATE ($(du_h "$STATE")), $ETC" && purge_data=1
  case "$DET_PKG" in
    deb*)
      if [ $purge_data = 1 ]; then
        run "apt purge pineda-web" as_root apt-get purge -y pineda-web
      else
        run "apt remove pineda-web" as_root apt-get remove -y pineda-web
      fi
      ;;
    rpm*) run "dnf remove pineda-web" as_root dnf remove -y pineda-web ;;
  esac
  if [ $purge_data = 1 ]; then
    rm_paths "$STATE and $ETC" "$STATE" "$ETC"
    remove_user
  fi
}

uninstall_service() {
  title "System service ($VENV)"
  need_sudo
  stop_units pineda-web.service pineda-web-guard.service
  rm_paths "service files" "$UNIT_DIR/pineda-web.service" "$UNIT_DIR/pineda-web-guard.service" \
    /usr/bin/pineda-web /etc/polkit-1/rules.d/49-pineda-web.rules
  rm_paths "$PREFIX" "$PREFIX"
  sysd daemon-reload
  if confirm_purge "$STATE ($(du_h "$STATE")), $ETC"; then
    rm_paths "$STATE and $ETC" "$STATE" "$ETC"
    remove_user
  else
    ok "Kept $STATE and $ETC (a reinstall picks them up)"
  fi
}

uninstall_pipx() {
  title "pipx: pinedaview $DET_PIPX"
  if [ -n "$DET_USER_UNIT" ]; then
    local unit="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/pineda-web.service"
    run "Stop the user service" systemctl --user disable --now pineda-web.service
    run "Remove $unit" rm -f "$unit"
    run "systemctl --user daemon-reload" systemctl --user daemon-reload
  fi
  run "pipx uninstall pinedaview" pipx uninstall pinedaview || pipx uninstall pineda-web
  local data="${XDG_DATA_HOME:-$HOME/.local/share}/pineda-web"
  if [ -d "$data" ] && confirm_purge "$data ($(du_h "$data"))"; then
    run "Remove $data" rm -rf "$data"
  fi
}

uninstall_updater() {
  title "Auto-updater"
  need_sudo
  stop_units pineda-update.timer pineda-update-check.timer
  rm_paths "updater files" "$UNIT_DIR"/pineda-update{,-check}.{service,timer} \
    /usr/local/bin/pineda-update /etc/sudoers.d/pineda-update /etc/default/pineda-update
  sysd daemon-reload
}

uninstall_kiosk() {
  title "Kiosk"
  need_sudo
  stop_units pineda-kiosk.service
  rm_paths "kiosk files" "$UNIT_DIR/pineda-kiosk.service" "$UNIT_DIR/pineda-kiosk.service.d" \
    /usr/local/bin/pineda-kiosk-launch
  sysd daemon-reload
  info "  failover (nginx + pineda-failover) is separate: see docs/OPERATIONS.md#standby-server"
}

cmd_uninstall() {
  banner
  detect
  local items=()
  [ -n "$DET_DOCKER" ] && items+=("docker|Docker container ($DET_DOCKER)")
  [ -n "$DET_PKG" ] && items+=("package|Package ($DET_PKG)")
  [ -n "$DET_SERVICE" ] && items+=("service|System service ($VENV)")
  [ -n "$DET_PIPX" ] && items+=("pipx|pipx ($DET_PIPX)")
  [ -n "$DET_UPDATER" ] && items+=("updater|Auto-updater timers")
  [ -n "$DET_KIOSK" ] && items+=("kiosk|Kiosk display service")
  if [ ${#items[@]} -eq 0 ]; then
    say "  Nothing to remove: no pineda-web install found on this machine."
    return 0
  fi
  if [ -n "$METHOD" ]; then
    local keep=()
    for it in "${items[@]}"; do
      case ",$METHOD," in *",${it%%|*},"* | *",all,"*) keep+=("$it") ;; esac
    done
    items=("${keep[@]}")
    [ ${#items[@]} -gt 0 ] || die "'$METHOD' isn't installed here. Run: $0 status"
  fi

  title "Found"
  for it in "${items[@]}"; do say "  • ${it#*|}"; done
  info "  Data (photos, database, settings) is kept unless you say otherwise."

  local chosen=()
  for it in "${items[@]}"; do
    if ask_yn "Remove ${it#*|}?" y; then chosen+=("${it%%|*}"); fi
  done
  [ ${#chosen[@]} -gt 0 ] || { say "  Nothing changed."; return 0; }

  for c in "${chosen[@]}"; do
    case "$c" in
      docker) uninstall_docker ;;
      package) uninstall_package ;;
      service) uninstall_service ;;
      pipx) uninstall_pipx ;;
      updater) uninstall_updater ;;
      kiosk) uninstall_kiosk ;;
    esac
  done
  title "${G}Done.${N}"
  [ "$PURGE" -eq 1 ] || say "  Data was kept. Reinstalling picks it up again; '$0 uninstall --purge' deletes it."
}

# ── menu & arguments ─────────────────────────────────────────────────────────
usage() {
  cat <<EOF
${B}pineda-web setup${N}

  $0                       guided menu
  $0 install   [options]   install the server
  $0 uninstall [options]   remove it (keeps data unless --purge)
  $0 status                what's installed and whether it answers
  $0 kiosk     [options]   make this device a full-screen kiosk display
  $0 updater               nightly auto-update from this git checkout

Install options
  --method M     docker | service | package | pipx | dev
  --dir DIR      docker: compose folder (default ~/pineda-web)
  --port N       docker: port to publish (default 8090)
  --file PATH    package: a .deb/.rpm to install
  --extras LIST  service/pipx: optional features, e.g. videos,depth
  --guard / --no-guard        service: nftables LAN guard (default on)
  --user-service / --no-user-service   pipx: run as a systemd user service
  --force        install even though another copy is already here

Kiosk options
  --url URL      dashboard URL the screen loads (LAN name/IP, not localhost)
  --user NAME    account the display runs as

Uninstall options
  --method LIST  only these: docker,package,service,pipx,updater,kiosk (or all)
  --purge        also delete photos, database, settings and secrets

Everywhere
  -y, --yes      accept defaults, ask nothing
  -n, --dry-run  print what would run, change nothing
  -h, --help     this help
EOF
}

menu() {
  banner
  detect
  local pick
  if anything_installed; then
    pick="$(choose "What would you like to do?" 1 \
      "Status|what's installed here" \
      "Install|another copy or method" \
      "Uninstall|remove pineda-web (keeps data)" \
      "Kiosk|make this device a full-screen display" \
      "Auto-updater|nightly updates from this checkout")"
  else
    pick="$(choose "What would you like to do?" 2 \
      "Status|what's installed here" \
      "Install|set up the server" \
      "Uninstall|remove pineda-web (keeps data)" \
      "Kiosk|make this device a full-screen display" \
      "Auto-updater|nightly updates from this checkout")"
  fi
  case "$pick" in
    1) cmd_status ;;
    2) cmd_install ;;
    3) cmd_uninstall ;;
    4) cmd_kiosk ;;
    5) cmd_updater ;;
  esac
}

parse() {
  while [ $# -gt 0 ]; do
    case "$1" in
      install | uninstall | remove | status | kiosk | updater | help) CMD="$1" ;;
      --method) METHOD="${2:?--method needs a value}"; shift ;;
      --method=*) METHOD="${1#*=}" ;;
      --dir) DOCKER_DIR="${2:?}"; shift ;;
      --port) PORT="${2:?}"; shift ;;
      --file) PKG_FILE="${2:?}"; shift ;;
      --extras) EXTRAS="${2:?}"; shift ;;
      --guard) GUARD=yes ;;
      --no-guard) GUARD=no ;;
      --user-service) USER_UNIT=yes ;;
      --no-user-service) USER_UNIT=no ;;
      --url) KIOSK_URL="${2:?}"; shift ;;
      --user) KIOSK_USER="${2:?}"; shift ;;
      --purge) PURGE=1 ;;
      --force) FORCE=1 ;;
      -y | --yes) YES=1 ;;
      -n | --dry-run) DRY_RUN=1 ;;
      -h | --help) CMD=help ;;
      *) usage >&2; die "Unknown argument: $1" ;;
    esac
    shift
  done
}

main() {
  parse "$@"
  case "$CMD" in
    "") if can_ask; then menu; else usage; fi ;;
    install) cmd_install ;;
    uninstall | remove) cmd_uninstall ;;
    status) cmd_status ;;
    kiosk) cmd_kiosk ;;
    updater) cmd_updater ;;
    help) usage ;;
  esac
  [ -s "$LOG" ] && info "Log: $LOG"
  return 0
}

main "$@"
