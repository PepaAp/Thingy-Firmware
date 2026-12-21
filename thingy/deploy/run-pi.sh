#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export SDL_VIDEODRIVER="${SDL_VIDEODRIVER:-kmsdrm}"
export SDL_RENDER_DRIVER="${SDL_RENDER_DRIVER:-opengles2}"
export THINGY_ASSETS="$PWD/assets/runtime"
exec ./target/release/thingy --fullscreen "$@"
