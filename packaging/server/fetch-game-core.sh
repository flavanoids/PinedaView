#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Fetch the NES emulator the kiosk plays games with into DIR (the
# [games] core_dir in config.toml): FCEUmm built for the browser
# (GPL-2.0, from arianrhodsandlot/retroarch-emscripten-build) and
# Nostalgist.js (MIT), which drives it. Pinned and checksummed; neither is
# kept in this repository. See docs/OPERATIONS.md#games.
#
#   sudo packaging/server/fetch-game-core.sh /var/lib/pineda-web/games-core
set -eu

DIR=${1:?usage: fetch-game-core.sh DIR}

CORE_URL=https://cdn.jsdelivr.net/gh/arianrhodsandlot/retroarch-emscripten-build@v1.22.2/retroarch/fceumm_libretro.zip
CORE_SHA=c890126923a13586b7735c4a551e6010afe06ed059dc8fdeb6b55d8fadf2cf1e
NOST_URL=https://registry.npmjs.org/nostalgist/-/nostalgist-0.23.0.tgz
NOST_SHA=529099b3993111b6f6f80e645f5321b5fd7c38734e54806ab8830b3e602e23ca

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

fetch() { # url sha file
    curl -fsSL -o "$tmp/$3" "$1"
    echo "$2  $tmp/$3" | sha256sum -c --quiet -
}

fetch "$CORE_URL" "$CORE_SHA" core.zip
fetch "$NOST_URL" "$NOST_SHA" nostalgist.tgz

mkdir -p "$DIR"
python3 -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])' \
    "$tmp/core.zip" "$tmp"
tar -xzf "$tmp/nostalgist.tgz" -C "$tmp" package/dist/nostalgist.js package/license
install -m 0644 "$tmp/fceumm_libretro.js" "$tmp/fceumm_libretro.wasm" "$DIR/"
install -m 0644 "$tmp/package/dist/nostalgist.js" "$DIR/nostalgist.js"
install -m 0644 "$tmp/package/license" "$DIR/nostalgist.LICENSE"
echo "Game core in $DIR:"
ls -l "$DIR"
