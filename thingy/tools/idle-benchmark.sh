#!/usr/bin/env bash
# Compare steady-state CPU usage on the same untouched Dashboard.
set -euo pipefail
cd "$(dirname "$0")/.."
seconds="${1:-30}"
idle_fps="${2:-5}"
export SDL_VIDEODRIVER="${SDL_VIDEODRIVER:-kmsdrm}"
export SDL_RENDER_DRIVER="${SDL_RENDER_DRIVER:-opengles2}"
echo "1/2: Continuous VSync reference"
./tools/benchmark.sh "$seconds" --fullscreen --idle-benchmark --continuous
echo
echo "2/2: Adaptive refresh ($idle_fps FPS idle target)"
./tools/benchmark.sh "$seconds" --fullscreen --idle-benchmark --idle-fps "$idle_fps"
echo
echo "Compare the two 'idle mode=' lines. cpu_one_core=100% means one CPU core fully occupied."
echo "This measures Thingy's process CPU use, not whole-board watts."
