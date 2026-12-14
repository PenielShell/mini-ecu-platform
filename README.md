# mini-ecu-platform

![CI](https://github.com/PenielShell/mini-ecu-platform/actions/workflows/ci.yml/badge.svg)

A small Bazel C++ workspace built around one piece of ECU logic — a 12-bit ADC
temperature sensor — used to exercise a full build pipeline end to end: hermetic
cross-compilation to aarch64, unit *and* integration tests, layered local and
remote caching, and CI that publishes its own build metrics to a dashboard.

The sensor is deliberately simple. The build around it is the point.

## How it fits together

```mermaid
flowchart TD
    SENSOR["sensor/ — TemperatureSensor (cc_library)"]
    APP["app/ — main (cc_binary)"]
    TOOLS["tools/ — dump_curve (cc_binary)"]

    UNIT["sensor_test — 10 unit tests"]
    SWEEP["sweep_test — all 4096 ADC counts"]
    INTEG["app_integration_test — py_test, runs the real binary"]

    HOST["host cc toolchain (clang/gcc)"]
    ZIG["hermetic_cc_toolchain — zig cc"]
    ELF["bazel-bin/app/main — ELF aarch64"]

    SENSOR --> APP
    SENSOR --> TOOLS
    SENSOR --> UNIT
    SENSOR --> SWEEP
    APP -. "data = [//app:main]" .-> INTEG

    APP --> HOST
    APP --> ZIG
    ZIG --> ELF

    T1["CI: test x86_64"]
    T2["CI: build arm64 cross"]
    BEP["bep.json + profile.json.gz"]
    PY["tools/build_metrics.py — redact + extract"]
    BRANCH["build-metrics branch — history.jsonl"]
    DASH["Next.js dashboard on Vercel"]

    HOST --> T1
    ZIG --> T2
    T1 --> BEP
    T2 --> BEP
    BEP --> PY
    PY --> BRANCH
    BRANCH --> DASH

    DISK["disk cache"]
    REMOTE["BuildBuddy remote cache"]
    DISK -.-> T1
    REMOTE -.-> T1
    DISK -.-> T2
    REMOTE -.-> T2
```

## Commands

### Build and test

```bash
bazel build //...                      # everything, host toolchain
bazel test //...                       # 4 test targets
bazel run //app:main                   # demo conversion table
bazel run //app:main -- tests/testdata/samples.txt
bazel run //tools:dump_curve -- 512    # transfer function as CSV
```

### Cross-compile for aarch64

No sysroot, no cross-gcc, nothing to install — `hermetic_cc_toolchain` brings
its own compiler.

```bash
bazel build --config=arm64 //app:main
file bazel-bin/app/main
# ELF 64-bit LSB executable, ARM aarch64, ... dynamically linked, for GNU/Linux

bazel build --config=arm64-static //app:main   # musl: no loader or libc needed
file bazel-bin/app/main
# ELF 64-bit LSB executable, ARM aarch64, ... statically linked
```

Run it on a target:

```bash
tools/run_arm64.sh                     # Docker / Podman / qemu-aarch64, auto-detected
scp bazel-bin/app/main tests/testdata/samples.txt pi@raspberrypi:~/
```

### Inspect the graph

```bash
bazel query 'deps(//app:main)'
bazel cquery --config=arm64 //app:main --output=files
```

### Caching

```bash
# The local disk cache lives in .bazelrc.local (gitignored):
#   build --disk_cache=~/.cache/bazel-disk/mini-ecu-platform

# Remote cache (needs BUILDBUDDY_API_KEY):
bazel build --config=buildbuddy \
  --remote_header=x-buildbuddy-api-key="$BUILDBUDDY_API_KEY" //...

tools/cache_benchmark.sh //...          # measures all three layers
CONFIG=arm64 tools/cache_benchmark.sh   # same, cross-compiling
```

### Build metrics

```bash
bazel test --build_event_json_file=bep.json --profile=profile.json.gz //...
python3 tools/build_metrics.py --bep bep.json --profile profile.json.gz \
  --out metrics.json --redact-bep bep.redacted.json
```

## Before / after: what the caches buy

Measured over all of `//...` with [`tools/cache_benchmark.sh`](tools/cache_benchmark.sh)
on 2026-12-14 (Mac15,6, 11 cores, macOS 26.6.2, Bazel 9.3.3). Every phase wipes
the output base; "clean" additionally wipes the repository and disk caches.

### Host build

| build | wall time | vs clean | actions |
|---|---|---|---|
| clean (all caches cold) | **43.5s** | 1.0x | 69 processes: 38 internal, 31 darwin-sandbox |
| disk cache warm | **20.1s** | **2.2x** | 69 processes: 31 disk cache hit, 38 internal |
| remote cache, disk off | **23.4s** | 1.9x | 69 processes: 31 remote cache hit, 38 internal |

### Cross build (`--config=arm64`)

| build | wall time | vs clean | actions |
|---|---|---|---|
| clean (all caches cold) | **39.2s** | 1.0x | 59 processes: 31 internal, 28 darwin-sandbox |
| disk cache warm | **19.3s** | **2.0x** | 59 processes: 28 disk cache hit, 31 internal |
| remote cache, disk off | **22.2s** | 1.8x | 59 processes: 28 remote cache hit, 31 internal |

Read the action column, not just the clock. Every action that executed on the
clean run came back as a hit on both warm layers — `31 darwin-sandbox` becomes
`31 disk cache hit`, then `31 remote cache hit` with the disk cache switched
off. That is a 100% hit rate on both. The `internal` actions are symlink and
runfiles bookkeeping that Bazel never caches.

**Why only ~2x, and not 10x?** Roughly 20s of every run is floor rather than
compiling: `bazel clean --expunge` discards the output base, so all three phases
pay for a server restart, module resolution, re-extracting the ~45 MB zig SDK
and `@rules_python`, and re-analysing the graph. No cache removes that floor.
The remote cache is *slower* than the disk cache (23.4s vs 20.1s) by design — a
remote hit is a network round trip, a disk hit is a local copy. Remote caching
is not there to beat the local disk; it is there so a fresh CI runner starts
from someone else's work instead of from nothing.

## Testing

Four targets, deliberately at different levels:

| Target | Kind | What it covers |
|---|---|---|
| `//sensor:sensor_test` | `cc_test`, gtest | conversion maths, guard bands, monotonicity |
| `//tests:sweep_test` | `cc_test`, gtest | every one of the 4096 ADC counts |
| `//tests:app_integration_test` | `py_test` | runs the **real compiled binary** as a subprocess |
| `//tests:build_metrics_test` | `py_test` | the metrics parser, including credential redaction |

The integration test is the one that earns its keep: it takes the binary in
through `data = ["//app:main"]`, resolves it from the runfiles tree, feeds it a
sample file and asserts on stdout and exit codes. That covers argument handling,
file parsing, output formatting and failure paths — wiring no unit test reaches.

## CI

Two build jobs plus a publisher — see [docs/ci.md](docs/ci.md) for detail.

- **`test (x86_64)`** — `bazel test //...`
- **`build (linux/arm64 cross)`** — `bazel build --config=arm64 //...`, then
  asserts `file` reports `ARM aarch64`. Without that assertion a toolchain
  misconfiguration would silently fall back to a host build and still pass green.

Both build jobs assert which compiler they got, via `bazel aquery`, before doing
anything else. Registering a zig toolchain that matches the *host* platform
silently makes it the host compiler, which broke this build twice — on macOS
through `darwin_*`, and on x86_64 Linux through `linux_amd64_*`, where the C++
tests passed their assertions and then aborted with `double free or corruption
(out)` at gtest teardown. Only the aarch64 cross toolchains are registered.
- **`publish-metrics`** — appends each run's metrics to the orphan
  `build-metrics` branch, which the dashboard reads.

Caching is layered: the bazelisk cache (the Bazel binary), the
repository/external cache (the zig SDK dominates a cold run), the disk cache
(archived by `setup-bazel`, keyed per job), and the BuildBuddy remote cache.

> **A raw BEP file leaks credentials.** The Build Event Protocol embeds the full
> command line, so `--remote_header=x-buildbuddy-api-key=...` appears in it five
> times over. CI never uploads the raw file — `tools/build_metrics.py
> --redact-bep` writes a scrubbed copy, and that is what gets uploaded.

## Dashboard

A small Next.js app charting build time, per-test duration, cache hit rate and
pass/fail across runs, deployed on Vercel. Source and deployment notes in
[dashboard/](dashboard/).

## Layout

```
MODULE.bazel        bzlmod deps: rules_cc, googletest, rules_python,
                    hermetic_cc_toolchain
.bazelrc            toolchain, warning, cache and --config definitions
.bazelrc.local      developer-local overrides (gitignored)
sensor/             TemperatureSensor library + unit tests
app/                cc_binary reading raw ADC counts from a file
tests/              integration tests + testdata
tools/              dump_curve, run_arm64.sh, cache_benchmark.sh,
                    build_metrics.py, publish_metrics.sh
dashboard/          Next.js build-metrics dashboard
docs/ci.md          CI, caching and metrics in detail
```

## Requirements

Bazel is pinned in `.bazelversion` (9.3.3) and fetched by Bazelisk, so a working
`bazelisk` is the only hard requirement. The C++ cross toolchain is hermetic,
and Python for the `py_test` targets comes from a pinned CPython 3.12 toolchain.
