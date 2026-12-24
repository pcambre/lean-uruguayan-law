#!/bin/sh
# Build and kernel-check UyLaw with bounded concurrency (default: 2 workers).
# Supports full `lake build` OR memory-bounded shard-by-shard `--incremental`
# builds for large Phase 3 corpora, plus `--record-metrics` -> results/build.json.
#
# Usage:
#   sh tools/build.sh [lake build targets...]
#   sh tools/build.sh --incremental [--record-metrics]
# Env:
#   LEAN_NUM_THREADS=2  MEM_CAP=9G
set -eu

cd "$(dirname "$0")/.."
export PATH="$HOME/.elan/bin:$PATH"
export LEAN_NUM_THREADS="${LEAN_NUM_THREADS:-2}"
MEM_CAP="${MEM_CAP:-9G}"

if ! command -v lake >/dev/null 2>&1; then
  echo "error: 'lake' not found in PATH or ~/.elan/bin." >&2
  echo "Install Lean 4 via elan first:" >&2
  echo "  curl https://elan.lean-lang.org/elan-init.sh -sSf | sh" >&2
  echo "  # or on macOS: brew install elan-init" >&2
  exit 127
fi

INCREMENTAL=0
RECORD_METRICS=0
TARGETS=""

for arg in "$@"; do
  case "$arg" in
    --incremental) INCREMENTAL=1 ;;
    --record-metrics) RECORD_METRICS=1 ;;
    *) TARGETS="$TARGETS $arg" ;;
  esac
done

run_lake() {
  if command -v systemd-run >/dev/null 2>&1 && systemctl --user show-environment >/dev/null 2>&1; then
    systemd-run --user --scope --quiet -p "MemoryMax=$MEM_CAP" -p MemorySwapMax=0 \
      env "LEAN_NUM_THREADS=$LEAN_NUM_THREADS" lake build "$@"
  else
    lake build "$@"
  fi
}

START_TS="$(date +%s)"

if [ "$INCREMENTAL" -eq 1 ]; then
  echo "build.sh: incremental sharded build (LEAN_NUM_THREADS=$LEAN_NUM_THREADS)"
  run_lake UyLaw.Basic UyLaw.Examples UyLaw.Subdivisions UyLaw.Rules.Constitution UyLaw.Rules.ConstSubdivisions UyLaw.Rules.CorpusSubdivisions UyLaw.Index
  for f in UyLaw/D/D*.lean; do
    [ -e "$f" ] || continue
    mod="UyLaw.D.$(basename "$f" .lean)"
    echo "build.sh: -> $mod"
    run_lake "$mod"
  done
  for f in UyLaw/C/C*.lean; do
    [ -e "$f" ] || continue
    mod="UyLaw.C.$(basename "$f" .lean)"
    echo "build.sh: -> $mod"
    run_lake "$mod"
  done
  run_lake UyLaw
else
  # shellcheck disable=SC2086
  run_lake $TARGETS
fi

END_TS="$(date +%s)"
ELAPSED="$((END_TS - START_TS))"

if [ "$RECORD_METRICS" -eq 1 ]; then
  TOOLCHAIN="$(tr -d '\r\n' < lean-toolchain)"
  D_COUNT="$(find UyLaw/D -maxdepth 1 -name 'D*.lean' | wc -l | tr -d ' ')"
  C_COUNT="$(find UyLaw/C -maxdepth 1 -name 'C*.lean' | wc -l | tr -d ' ')"
  BUILD_MODE="standard"
  [ "$INCREMENTAL" -eq 1 ] && BUILD_MODE="incremental"
  mkdir -p results
  cat > results/build.json <<EOF
{
  "toolchain": "$TOOLCHAIN",
  "mode": "$BUILD_MODE",
  "lean_num_threads": $LEAN_NUM_THREADS,
  "data_shards": $D_COUNT,
  "check_shards": $C_COUNT,
  "elapsed_seconds": $ELAPSED,
  "built_at": "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
}
EOF
  echo "build.sh: wrote results/build.json (${ELAPSED}s, ${D_COUNT} D-shards, ${C_COUNT} C-shards)"
fi
