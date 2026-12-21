#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
seconds="${1:-30}"
if [[ $# -gt 0 ]]; then shift; fi
mkdir -p benchmarks
stamp="$(date +%Y%m%d-%H%M%S)"
bin=./target/release/thingy
[[ -x "$bin" ]] || { echo "Build release binary first: cargo build --release"; exit 1; }
args=("$bin" --benchmark "$seconds" --csv "benchmarks/$stamp.csv" "$@")
if [[ -x /usr/bin/time ]]; then
    /usr/bin/time -v "${args[@]}" 2>&1 | tee "benchmarks/$stamp.txt"
else
    "${args[@]}" 2>&1 | tee "benchmarks/$stamp.txt"
fi
echo "Saved benchmarks/$stamp.txt and benchmarks/$stamp.csv"
