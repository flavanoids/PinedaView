#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Install or update clock-render on this box: the services that draw the
# Photo Clock as video (docs/CLOCK_VIDEO.md). Run from a checkout whose web
# packages are installed (pnpm install), as root. Safe to run again.
#
#   scripts/ops/install-clock-render.sh [--gpu /dev/dri/renderD128]
#                                   [--threads 8] [--from HOST]
#
# --from: a box that has it already: its models and finished layers are
# copied, which saves the downloads and hours of preparing.
set -euo pipefail

HOME_DIR=/opt/pineda-clock-render
ENV_FILE=/etc/pineda-web/clock-render.env
LAMA_URL=https://github.com/enesmsahin/simple-lama-inpainting/releases/download/v0.1.0/big-lama.pt
LAMA_SHA=344c77bbcb158f17dd143070d1e789f38a66c04202311ae3a258ef66667a9ea9
FACES_URL=https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx
FACES_SHA=8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4
GPU=/dev/dri/renderD128
# Kept from the last run unless given: DEPTH_MODEL=... scripts/ops/install-clock-render.sh
DEPTH=${DEPTH_MODEL:-$(sed -n 's/^DEPTH_MODEL=//p' "$ENV_FILE" 2>/dev/null || true)}
DEPTH=${DEPTH:-depth-anything/Depth-Anything-V2-Small-hf}
THREADS=$(($(nproc) / 2))
FROM=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --gpu) GPU=$2; shift 2 ;;
    --threads) THREADS=$2; shift 2 ;;
    --from) FROM=$2; shift 2 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

cd "$(dirname "$0")/../.."
[[ -e $GPU ]] || { echo "no GPU at $GPU" >&2; exit 1; }
command -v ffmpeg >/dev/null || { echo "ffmpeg is needed" >&2; exit 1; }
command -v uv >/dev/null || { echo "uv is needed" >&2; exit 1; }
if ! ffmpeg -v error -vaapi_device "$GPU" -f lavfi -i testsrc2=s=1920x1200:r=40:d=0.2 \
  -vf format=nv12,hwupload -c:v h264_vaapi -f null - 2>/dev/null; then
  echo "$GPU can't encode H.264: install its VA-API driver (AMD: mesa-va-drivers)" >&2
  exit 1
fi

echo "== the page"
if command -v pnpm >/dev/null && [[ -d web/node_modules ]]; then
  pnpm --filter @pineda-web/client run build:clock-video
elif [[ -n $FROM ]]; then
  rsync -a "$FROM:$HOME_DIR/app/dist/" clock-render/dist/
fi
[[ -f clock-render/dist/index.html ]] || { echo "build it first: pnpm install" >&2; exit 1; }

echo "== the programs"
install -d "$HOME_DIR"/{app,layers,models/hf,browsers}
rsync -a --delete --exclude __pycache__ clock-render/ "$HOME_DIR/app/"
[[ -x $HOME_DIR/venv/bin/python ]] || uv venv --python 3.13 "$HOME_DIR/venv"
uv pip install -q --python "$HOME_DIR/venv/bin/python" \
  --extra-index-url https://download.pytorch.org/whl/cpu -r clock-render/requirements.txt
PLAYWRIGHT_BROWSERS_PATH=$HOME_DIR/browsers \
  "$HOME_DIR/venv/bin/python" -m playwright install chromium >/dev/null

echo "== the models"
if [[ -n $FROM ]]; then
  rsync -a "$FROM:$HOME_DIR/models/" "$HOME_DIR/models/"
  rsync -a --ignore-existing --exclude '.*' "$FROM:$HOME_DIR/layers/" "$HOME_DIR/layers/"
fi
LAMA=$HOME_DIR/models/big-lama.pt
[[ -f $LAMA ]] || curl -fL --retry 3 -o "$LAMA" "$LAMA_URL"
FACES=$HOME_DIR/models/face_detection_yunet_2023mar.onnx
[[ -f $FACES ]] || curl -fL --retry 3 -o "$FACES" "$FACES_URL"
printf '%s  %s\n' "$LAMA_SHA" "$LAMA" "$FACES_SHA" "$FACES" | sha256sum -c --quiet
HF_HOME=$HOME_DIR/models/hf "$HOME_DIR/venv/bin/python" -c "
from huggingface_hub import snapshot_download
import sys
try:
    snapshot_download('$DEPTH', local_files_only=True)
except Exception:
    snapshot_download('$DEPTH')"

echo "== the services"
if [[ ! -f $ENV_FILE ]]; then
  cat >"$ENV_FILE" <<EOF
SERVER=http://127.0.0.1:8090
PHOTOS=/var/lib/pineda-web/photos
GPU=$GPU
THREADS=$THREADS
DEPTH_MODEL=$DEPTH
EOF
elif grep -q '^DEPTH_MODEL=' "$ENV_FILE"; then
  sed -i "s|^DEPTH_MODEL=.*|DEPTH_MODEL=$DEPTH|" "$ENV_FILE"
else
  echo "DEPTH_MODEL=$DEPTH" >>"$ENV_FILE"
fi
install -m 644 packaging/server/pineda-clock-render.service packaging/server/pineda-clock-prep.service \
  /etc/systemd/system/
systemctl daemon-reload
systemctl enable --quiet pineda-clock-render.service pineda-clock-prep.service
systemctl restart pineda-clock-render.service pineda-clock-prep.service
systemctl --no-pager --lines 0 status pineda-clock-render.service pineda-clock-prep.service | grep -E 'service -|Active'
if ! grep -q '^\[clock_video\]' /etc/pineda-web/config.toml; then
  echo
  echo "Now turn it on: add to /etc/pineda-web/config.toml and restart pineda-web"
  echo '  [clock_video]'
  echo '  dir = "/run/pineda-clock-video"'
fi
