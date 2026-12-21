#!/usr/bin/env bash
# Alternate eager and staged startup runs. No cache dropping or OS changes.
set -euo pipefail
cd "$(dirname "$0")/.."
runs="${1:-3}"
if [[ ! "$runs" =~ ^[1-9]$|^10$ ]]; then echo "Usage: $0 [runs per mode: 1..10]" >&2; exit 2; fi
export SDL_VIDEODRIVER="${SDL_VIDEODRIVER:-kmsdrm}"
export SDL_RENDER_DRIVER="${SDL_RENDER_DRIVER:-opengles2}"
export THINGY_ASSETS="${THINGY_ASSETS:-$PWD/assets/runtime}"
bin=./target/release/thingy
[[ -x "$bin" ]] || { echo "Build release binary first."; exit 1; }
mkdir -p benchmarks
log="benchmarks/startup-$(date +%Y%m%d-%H%M%S).txt"
run_mode(){
    local mode="$1"
    shift
    echo "=== startup round $i/$runs: $mode ===" | tee -a "$log"
    "$bin" --fullscreen --startup-check "$@" 2>&1 | tee -a "$log"
    # Allow the prior KMSDRM session to release before relaunching.
    sleep 1
}
for (( i=1;i<=runs;i++ )); do
    if (( i % 2 == 1 )); then
        run_mode eager --eager-assets
        run_mode staged
    else
        run_mode staged
        run_mode eager --eager-assets
    fi
done
echo | tee -a "$log"
echo "=== Startup summary (median across $runs runs per mode) ===" | tee -a "$log"
for mode in eager staged; do
    for field in first_frame_ms all_assets_ms; do
        values="$(awk -v mode="$mode" -v field="$field" '
            /^startup result:/ && $0 ~ ("mode=" mode " ") {
                for (i=1;i<=NF;i++) if (index($i,field "=")==1) {
                    split($i,v,"="); print v[2]
                }
            }' "$log" | sort -n)"
        count="$(printf '%s\n' "$values" | awk 'NF{n++}END{print n+0}')"
        if [[ "$count" != "$runs" ]]; then echo "Incomplete startup results for $mode/$field; see $log" >&2; exit 1; fi
        median="$(printf '%s\n' "$values" | awk 'NF{a[++n]=$1}END{if(n%2)printf "%.1f",a[(n+1)/2];else printf "%.1f",(a[n/2]+a[n/2+1])/2}')"
        echo "$mode $field median=$median" | tee -a "$log"
    done
done
echo "Saved $log"
