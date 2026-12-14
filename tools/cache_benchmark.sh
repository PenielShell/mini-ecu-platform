#!/usr/bin/env bash
# Measures a clean build against a cache-warm build of the same targets.
#
#   tools/cache_benchmark.sh                     # //... with a disk cache
#   tools/cache_benchmark.sh //app:main          # one target
#   CONFIG=arm64 tools/cache_benchmark.sh        # cross-compile instead
#
# Phase 1 wipes the output base, the repository cache and the disk cache, so it
# measures a from-scratch build: module resolution, toolchain download, every
# compile and link. Phase 2 wipes only the output base, leaving the caches warm,
# so it measures what a CI run costs on a cache hit.
set -euo pipefail

cd "$(dirname "$0")/.."

TARGETS="${*:-//...}"
CONFIG="${CONFIG:-}"
WORK="${TMPDIR:-/tmp}/mini-ecu-bench.$$"
DISK_CACHE="${WORK}/disk"
REPO_CACHE="${WORK}/repo"
mkdir -p "${DISK_CACHE}" "${REPO_CACHE}"
trap 'rm -rf "${WORK}"' EXIT

FLAGS=(--disk_cache="${DISK_CACHE}" --repository_cache="${REPO_CACHE}")
[ -n "${CONFIG}" ] && FLAGS+=("--config=${CONFIG}")

# Seconds, with sub-second precision, portable across macOS and Linux.
now() { python3 -c 'import time; print(f"{time.time():.3f}")'; }

run_phase() {
  local label="$1"
  shift
  local start finish
  start="$(now)"
  if ! bazel build "${FLAGS[@]}" ${TARGETS} >"${WORK}/${label}.log" 2>&1; then
    echo "build failed in phase '${label}':" >&2
    tail -20 "${WORK}/${label}.log" >&2
    exit 1
  fi
  finish="$(now)"
  python3 -c "print(f'{${finish} - ${start}:.1f}')"
}

# Bazel's own tally, e.g. "69 processes: 29 disk cache hit, 15 internal, ...".
summarize() {
  sed -nE 's/^INFO: ([0-9]+ processes.*)\.$/\1/p' "${WORK}/$1.log" | tail -1
}

echo "targets: ${TARGETS}${CONFIG:+  config: ${CONFIG}}"

bazel clean --expunge >/dev/null 2>&1
CLEAN="$(run_phase clean)"
CLEAN_PROCS="$(summarize clean)"

# Keep the disk and repository caches; throw away everything else.
bazel clean --expunge >/dev/null 2>&1
CACHED="$(run_phase cached)"
CACHED_PROCS="$(summarize cached)"

SPEEDUP="$(python3 -c "print(f'{${CLEAN} / max(${CACHED}, 0.001):.1f}')")"

printf '\n| build | wall time | actions |\n'
printf -- '|---|---|---|\n'
printf '| clean (cold caches) | %ss | %s |\n' "${CLEAN}" "${CLEAN_PROCS}"
printf '| cached (warm caches) | %ss | %s |\n' "${CACHED}" "${CACHED_PROCS}"
printf '| **speedup** | **%sx** | |\n\n' "${SPEEDUP}"

# Feed the GitHub Actions job summary when running in CI.
if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  {
    printf '### Cache benchmark: `%s`%s\n\n' "${TARGETS}" "${CONFIG:+ (config: $CONFIG)}"
    printf '| build | wall time | actions |\n|---|---|---|\n'
    printf '| clean (cold caches) | %ss | %s |\n' "${CLEAN}" "${CLEAN_PROCS}"
    printf '| cached (warm caches) | %ss | %s |\n' "${CACHED}" "${CACHED_PROCS}"
    printf '| **speedup** | **%sx** | |\n\n' "${SPEEDUP}"
  } >>"${GITHUB_STEP_SUMMARY}"
fi
