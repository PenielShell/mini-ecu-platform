#!/usr/bin/env bash
# Build //app:main for linux/arm64 and run it on the sample input.
#
#   tools/run_arm64.sh            # static musl build (runs anywhere arm64)
#   tools/run_arm64.sh arm64      # glibc build (needs a glibc 2.28+ image)
#
# Picks whichever runner is available: Docker, Podman, or user-mode QEMU.
set -euo pipefail

CONFIG="${1:-arm64-static}"
IMAGE="${IMAGE:-arm64v8/debian:12-slim}"

cd "$(dirname "$0")/.."

bazel build "--config=${CONFIG}" //app:main
BIN="$(bazel cquery "--config=${CONFIG}" //app:main --output=files 2>/dev/null | tail -1)"
SAMPLES="tests/testdata/samples.txt"

echo "--- built -------------------------------------------------------------"
file "${BIN}"
echo "--- running -----------------------------------------------------------"

if command -v docker >/dev/null 2>&1; then
  echo "runner: docker (--platform linux/arm64, ${IMAGE})"
  exec docker run --rm --platform linux/arm64 \
    -v "${PWD}/${BIN}:/app/main:ro" \
    -v "${PWD}/${SAMPLES}:/app/samples.txt:ro" \
    "${IMAGE}" /app/main /app/samples.txt
elif command -v podman >/dev/null 2>&1; then
  echo "runner: podman (--platform linux/arm64, ${IMAGE})"
  exec podman run --rm --platform linux/arm64 \
    -v "${PWD}/${BIN}:/app/main:ro" \
    -v "${PWD}/${SAMPLES}:/app/samples.txt:ro" \
    "${IMAGE}" /app/main /app/samples.txt
elif command -v qemu-aarch64 >/dev/null 2>&1; then
  echo "runner: qemu-aarch64 (user mode)"
  exec qemu-aarch64 "${BIN}" "${SAMPLES}"
elif command -v qemu-aarch64-static >/dev/null 2>&1; then
  echo "runner: qemu-aarch64-static (user mode)"
  exec qemu-aarch64-static "${BIN}" "${SAMPLES}"
fi

cat >&2 <<MSG
No arm64 runner found (looked for docker, podman, qemu-aarch64).

  macOS:  brew install colima docker && colima start --arch aarch64
  Linux:  sudo apt install qemu-user-static podman

Or copy the binary to a Raspberry Pi and run it there:

  scp "${BIN}" tests/testdata/samples.txt pi@raspberrypi:~/
  ssh pi@raspberrypi './main samples.txt'
MSG
exit 1
