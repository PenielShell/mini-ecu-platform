# CI and build caching

Two workflows:

| Workflow | Trigger | What it does |
|---|---|---|
| [`ci.yml`](../.github/workflows/ci.yml) | push to `main`, PRs, manual | `bazel test //...` on x86_64, and `bazel build --config=arm64 //...` |
| [`cache-benchmark.yml`](../.github/workflows/cache-benchmark.yml) | manual, weekly Monday 06:00 UTC | Measures a clean build against a cache-warm one |

## Build metrics

Both build jobs pass `--build_event_json_file=bep.json --profile=profile.json.gz`
and upload all three files as the `build-metrics-<job>` artifact:

| File | What it is |
|---|---|
| `bep.json` | Build Event Protocol stream, **redacted** (see below) |
| `profile.json.gz` | Chrome-trace profile, openable in `chrome://tracing` or Perfetto |
| `metrics.json` | The extracted record, produced by `tools/build_metrics.py` |

[`tools/build_metrics.py`](../tools/build_metrics.py) reduces the BEP and profile
to one flat record: build time (elapsed, wall, analysis and execution phases,
critical path), per-test durations and pass/fail, and cache hits broken out by
runner. It is covered by `//tests:build_metrics_test`.

### A raw BEP leaks your API key

A BEP stream embeds the full command line, so `--remote_header=x-buildbuddy-api-key=...`
lands in it verbatim — five times over, across the `started`,
`unstructuredCommandLine`, `optionsParsed` and `structuredCommandLine` events.
Uploading a raw BEP as a workflow artifact therefore publishes that key to
anyone who can download artifacts.

So CI never uploads the raw file. `--redact-bep` writes a scrubbed copy, which
replaces the original before the upload step:

```bash
python3 tools/build_metrics.py --bep bep.json --redact-bep bep.redacted.json ...
rm -f bep.json && mv bep.redacted.json bep.json
```

Redaction works two ways: a regex over `name=value` pairs whose name looks like
a credential, and a literal scrub of the values of the env vars named by
`--secret-env` (default `BUILDBUDDY_API_KEY`). The second is the belt to the
first's braces — it catches a secret whose surrounding text gives no clue.

### Trend history

`publish-metrics` runs after both build jobs on pushes to `main` and appends the
records to an orphan `build-metrics` branch via
[`tools/publish_metrics.sh`](../tools/publish_metrics.sh):

```
data/<started_ms>-<job>.json   one file per invocation
history.jsonl                  rebuilt from data/, oldest first
```

An orphan branch keeps this churn out of `main`'s history. One job pushes, after
both builds, so there is never a concurrent write. Run it locally with `PUSH=0`
to commit to the local branch without touching the remote; the script fetches
and resets to `origin/<branch>` first, because the remote is authoritative and a
stale local copy would push a history with other runs' records missing.

The branch also carries a `vercel.json` that the script writes:

```json
{ "git": { "deploymentEnabled": { "build-metrics": false } } }
```

Without it, a Vercel project whose Root Directory is `dashboard` tries to build
every push to this branch and fails with *"The specified Root Directory
'dashboard' does not exist"* — correctly, since the branch holds data and no
app. Vercel reads `vercel.json` from the commit it is about to deploy, so having
it on the branch is what prevents the attempt.

The [dashboard](../dashboard/) reads `history.jsonl`.

## Jobs

**`test (x86_64)`** runs the full test suite on `ubuntu-24.04`, compiled with the
runner's own toolchain.

It did not always. `linux_amd64_gnu.2.28` was registered alongside the arm64
toolchains, and on an x86_64 Linux runner that matches the host target platform,
so zig silently became the host compiler. Both `cc_test` targets then passed
their assertions and aborted at gtest's global teardown:

```
[----------] Global test environment tear-down
double free or corruption (out)
```

The same mistake had already broken macOS once, via the `darwin_*` toolchains
that the README's `@zig_sdk//toolchain/...` wildcard registers. Only the aarch64
cross toolchains are registered now, so the host compiler is the platform's own
on every OS — which is also what makes a local macOS result predict a CI result.

Because this bit twice and silently, both jobs now assert their toolchain with
`bazel aquery` before doing anything else: the host job fails if the compile
command references `hermetic_cc_toolchain` or `zig_config`, and the cross job
fails if it does not reference `aarch64-linux`.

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

### Where the key lives

| Place | Purpose |
|---|---|
| `.env` (gitignored) | Local builds and `tools/cache_benchmark.sh`, which reads it automatically |
| GitHub repository secret `BUILDBUDDY_API_KEY` | CI. Setting `.env` does **not** configure CI |
| `.env.example` (committed) | Documents the variable name, never a value |

Never let the key reach stdout. Note that `${BUILDBUDDY_API_KEY:-fallback}`
expands to the *value* when the variable is set, so it is not safe in a status
message; test it with `[ -n "${BUILDBUDDY_API_KEY:-}" ]` instead.

## Measured: clean vs cached

Measured locally on 2026-12-14 (Mac15,6, 11 cores, macOS 26.6.2, Bazel 9.3.3)
over all of `//...`. CI numbers will differ — a GitHub runner has fewer cores
and fetches caches over a different network path — but the shape holds.

### Host build (`bazel build //...`)

| build | wall time | vs clean | actions |
|---|---|---|---|
| clean (all caches cold) | 43.5s | 1.0x | 69 processes: 38 internal, 31 darwin-sandbox |
| disk cache warm | 20.1s | 2.2x | 69 processes: 31 disk cache hit, 38 internal |
| remote cache (BuildBuddy, disk cache off) | 23.4s | 1.9x | 69 processes: 31 remote cache hit, 38 internal |

### Cross build (`bazel build --config=arm64 //...`)

| build | wall time | vs clean | actions |
|---|---|---|---|
| clean (all caches cold) | 39.2s | 1.0x | 59 processes: 31 internal, 28 darwin-sandbox |
| disk cache warm | 19.3s | 2.0x | 59 processes: 28 disk cache hit, 31 internal |
| remote cache (BuildBuddy, disk cache off) | 22.2s | 1.8x | 59 processes: 28 remote cache hit, 31 internal |

Read the action column, not just the clock. Every action that actually executed
on the clean run came back as a hit on the warm runs — `31 darwin-sandbox`
becomes `31 disk cache hit`, then `31 remote cache hit` when the disk cache is
switched off. That is a 100% hit rate on both layers. The `internal` actions are
symlink and runfiles bookkeeping that Bazel never caches.

The remote cache is slightly *slower* than the disk cache (23.4s vs 20.1s),
which is expected: a remote hit is a network round trip plus a download, a disk
hit is a local copy. Remote caching is not there to beat the local disk, it is
there so a fresh CI runner, or a colleague who has never built the tree, starts
from someone else's work instead of from nothing.

So why only ~2x overall? Roughly 20s of every run is floor, not compiling.
`bazel clean --expunge` discards the output base, so all three phases pay for a
server restart, module resolution, re-extracting the zig SDK and
`@rules_python`, and re-analysing the graph. Caching cannot remove that floor —
which is the honest answer to "how much will BuildBuddy save us" on a tree this
small. The caches earn their keep on a bigger graph, on slower runner hardware,
and on the ~45 MB zig SDK download that dominates a truly cold run.

Reproduce with:

```bash
tools/cache_benchmark.sh //...            # host
CONFIG=arm64 tools/cache_benchmark.sh     # cross-compile
```

The script wipes the output base, repository cache and disk cache for the clean
phase, then wipes only the output base for the cached phase, so the difference
is attributable to the caches rather than to an incremental build.
