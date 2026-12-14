#!/usr/bin/env bash
# Measures a clean build against cache-warm builds of the same targets.
#
#   tools/cache_benchmark.sh                     # //... with a disk cache
#   tools/cache_benchmark.sh //app:main          # one target
#   CONFIG=arm64 tools/cache_benchmark.sh        # cross-compile instead
#
# Phases:
#   clean   -- no output base, no repository cache, no disk cache, no remote.
#              Module resolution, toolchain download, every compile and link.
#   disk    -- output base wiped, disk cache warm. What CI costs on a disk hit.
#   remote  -- output base wiped, disk cache OFF, remote cache warm. Only runs
#              when BUILDBUDDY_API_KEY is set; isolates the remote cache so the
#              disk cache cannot mask it.
#
# The API key is read from the environment (or .env) and is never printed.
set -euo pipefail

cd "$(dirname "$0")/.."

# Pick up BUILDBUDDY_API_KEY from .env if it is not already exported.
if [ -z "${BUILDBUDDY_API_KEY:-}" ] && [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

TARGETS="${*:-//...}"
CONFIG="${CONFIG:-}"
WORK="${TMPDIR:-/tmp}/mini-ecu-bench.$$"
mkdir -p "${WORK}/disk" "${WORK}/repo"
trap 'rm -rf "${WORK}"' EXIT

BASE=(--repository_cache="${WORK}/repo")
[ -n "${CONFIG}" ] && BASE+=("--config=${CONFIG}")

REMOTE=()
if [ -n "${BUILDBUDDY_API_KEY:-}" ]; then
  REMOTE=(
    --config=buildbuddy
    --remote_header=x-buildbuddy-api-key="${BUILDBUDDY_API_KEY}"
  )
fi

now() { python3 -c 'import time; print(f"{time.time():.3f}")'; }

# Bazel's own tally, e.g. "69 processes: 29 disk cache hit, 15 internal, ...".
summarize() {
  sed -nE 's/^INFO: ([0-9]+ processes.*)\.$/\1/p' "${WORK}/$1.log" | tail -1
}

# run_phase <label> <extra flags...>; echoes elapsed seconds.
run_phase() {
  local label="$1"
  shift
  local start finish
  start="$(now)"
  if ! bazel build "${BASE[@]}" "$@" ${TARGETS} >"${WORK}/${label}.log" 2>&1; then
    echo "build failed in phase '${label}':" >&2
    # Strip anything resembling the key before showing the tail.
    sed -E 's/x-buildbuddy-api-key=[^ ]*/x-buildbuddy-api-key=***/g' \
      "${WORK}/${label}.log" | tail -20 >&2
    exit 1
  fi
  finish="$(now)"
  python3 -c "print(f'{${finish} - ${start}:.1f}')"
}

rel() { python3 -c "print(f'{$1 / max($2, 0.001):.1f}x')"; }

echo "targets: ${TARGETS}${CONFIG:+  config: ${CONFIG}}"
# Never interpolate the key itself: ${VAR:-default} expands to the VALUE when
# the variable is set, which would print the secret.
if [ -n "${BUILDBUDDY_API_KEY:-}" ]; then
  echo "remote cache: enabled"
else
  echo "remote cache: disabled (no BUILDBUDDY_API_KEY)"
fi

bazel clean --expunge >/dev/null 2>&1
CLEAN="$(run_phase clean --disk_cache="${WORK}/disk")"

bazel clean --expunge >/dev/null 2>&1
DISK="$(run_phase disk --disk_cache="${WORK}/disk")"

ROWS=""
if [ ${#REMOTE[@]} -gt 0 ]; then
  # Populate the remote cache, then measure a build that can only hit it.
  bazel clean --expunge >/dev/null 2>&1
  run_phase remote_populate --disk_cache= "${REMOTE[@]}" >/dev/null

  bazel clean --expunge >/dev/null 2>&1
  REMOTE_T="$(run_phase remote --disk_cache= "${REMOTE[@]}")"
  ROWS="$(printf '| remote cache (BuildBuddy, disk cache off) | %ss | %s | %s |\n' \
    "${REMOTE_T}" "$(rel "${CLEAN}" "${REMOTE_T}")" "$(summarize remote)")"
fi

emit() {
  printf '\n| build | wall time | vs clean | actions |\n'
  printf -- '|---|---|---|---|\n'
  printf '| clean (all caches cold) | %ss | 1.0x | %s |\n' "${CLEAN}" "$(summarize clean)"
  printf '| disk cache warm | %ss | %s | %s |\n' \
    "${DISK}" "$(rel "${CLEAN}" "${DISK}")" "$(summarize disk)"
  [ -n "${ROWS}" ] && printf '%s' "${ROWS}"
  printf '\n'
}

emit
[ -n "${GITHUB_STEP_SUMMARY:-}" ] && {
  printf '### Cache benchmark: `%s`%s\n' "${TARGETS}" "${CONFIG:+ (config: $CONFIG)}"
  emit
} >>"${GITHUB_STEP_SUMMARY}"
exit 0
