# CI and build caching

Two workflows:

| Workflow | Trigger | What it does |
|---|---|---|
| [`ci.yml`](../.github/workflows/ci.yml) | push to `main`, PRs, manual | `bazel test //...` on x86_64, and `bazel build --config=arm64 //...` |
| [`cache-benchmark.yml`](../.github/workflows/cache-benchmark.yml) | manual, weekly Monday 06:00 UTC | Measures a clean build against a cache-warm one |

## Jobs

**`test (x86_64)`** runs the full test suite on `ubuntu-24.04`. Note that on an
x86_64 Linux host the registered `linux_amd64_gnu.2.28` zig toolchain matches
the host platform, so CI compiles with zig while a macOS checkout compiles with
Apple clang. That is deliberate — it is the same compiler the release artifact
is built with — but it does mean a macOS-only failure can hide from CI.

**`build (linux/arm64 cross)`** cross-compiles everything for aarch64 and then
asserts on the result:

```bash
file "$bin" | grep -q 'ARM aarch64' || exit 1
```

Without that check a toolchain misconfiguration would silently fall back to a
host build and the job would still pass green. The binary is uploaded as the
`app-main-linux-arm64` artifact.

## Caching

Three layers, in the order Bazel consults them:

1. **Bazelisk cache** — the Bazel binary named in `.bazelversion`.
2. **Repository / external cache** — downloaded modules. The zig SDK is ~45 MB
   and dominates a cold run.
3. **Disk cache** — action outputs, archived by `setup-bazel` between runs and
   keyed per job so the host and cross builds do not evict each other.

`--disk_cache` is intentionally **not** set in `.bazelrc`. `setup-bazel` sets it
itself so it knows which directory to archive; a workspace-level value would
point the build at a directory the action never caches. For a local disk cache,
put it in `.bazelrc.local` (gitignored, loaded by `try-import`):

```
build --disk_cache=~/.cache/bazel-disk/mini-ecu-platform
```

Pull requests restore the caches but do not save them (`cache-save: false`), so
a PR cannot poison the cache on `main`.

## Remote cache (BuildBuddy)

The free tier at [app.buildbuddy.io](https://app.buildbuddy.io) covers a project
this size. The configuration lives in `.bazelrc` under `--config=buildbuddy`,
but **the API key is not committed** — it is passed per invocation:

```bash
bazel build --config=buildbuddy \
  --remote_header=x-buildbuddy-api-key="$BUILDBUDDY_API_KEY" //...
```

To enable it in CI, add the key as a repository secret named
`BUILDBUDDY_API_KEY` (Settings → Secrets and variables → Actions). Until that
secret exists both jobs log a notice and fall back to the disk cache alone;
they do not fail. Forked pull requests never receive the secret, so they take
the same fallback rather than opening an unauthenticated connection.

`--config=buildbuddy-readonly` adds `--noremote_upload_local_results` for
contexts that should read the cache but not write to it.

## Measured: clean vs cached

Measured locally on 2026-12-14 (Mac15,6, 11 cores, macOS 26.6.2, Bazel 9.3.3)
over all of `//...`. CI numbers will differ — a GitHub runner has fewer cores
and must also fetch the caches over the network — but the shape holds.

### Host build (`bazel build //...`)

| build | wall time | actions |
|---|---|---|
| clean (cold caches) | 37.3s | 69 processes: 38 internal, 31 darwin-sandbox |
| cached (warm caches) | 19.8s | 69 processes: 31 disk cache hit, 38 internal |
| **speedup** | **1.9x** | |

### Cross build (`bazel build --config=arm64 //...`)

| build | wall time | actions |
|---|---|---|
| clean (cold caches) | 40.2s | 59 processes: 31 internal, 28 darwin-sandbox |
| cached (warm caches) | 19.7s | 59 processes: 28 disk cache hit, 31 internal |
| **speedup** | **2.0x** | |

Read the action column, not just the clock: every action that actually executed
on the clean run (31 sandboxed, and 28 for the cross build) came back as a disk
cache hit on the second run — a 100% hit rate. The `internal` actions are
symlink and runfiles bookkeeping that Bazel never caches.

So why only ~2x? Because roughly 20s of each run is floor, not compiling:
`bazel clean --expunge` discards the output base, so both runs pay for a server
restart, module resolution, re-extracting the zig SDK and `@rules_python`, and
re-analysing the graph. A remote cache does not remove that floor either —
which is the honest answer to "how much will BuildBuddy save us" on a tree this
small. The caches earn their keep on a bigger graph, on slower runner
hardware, and on the zig SDK download, which dominates a truly cold run.

Reproduce with:

```bash
tools/cache_benchmark.sh //...            # host
CONFIG=arm64 tools/cache_benchmark.sh     # cross-compile
```

The script wipes the output base, repository cache and disk cache for the clean
phase, then wipes only the output base for the cached phase, so the difference
is attributable to the caches rather than to an incremental build.
