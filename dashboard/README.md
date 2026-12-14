# Build metrics dashboard

A small Next.js app charting Bazel build time, test results and cache hits per
CI run, for [mini-ecu-platform](../).

## Where the data comes from

```
CI run
  └─ bazel test/build --build_event_json_file=bep.json --profile=profile.json.gz
       └─ tools/build_metrics.py  ->  metrics.json   (one record per invocation)
            ├─ uploaded as a workflow artifact
            └─ tools/publish_metrics.sh  ->  `build-metrics` branch
                 └─ history.jsonl  <-  this dashboard reads it
```

The dashboard fetches `history.jsonl` from the metrics branch over HTTP and
revalidates every 5 minutes. It needs no database and no build step in CI.

If the fetch fails, or `NEXT_PUBLIC_METRICS_REPO` is unset, the page falls back
to `lib/sample-history.json` and says so in a banner. That sample is three real
local runs captured on 2026-12-14 — a clean build, a cache-warm rebuild, and one
with a deliberately broken test — not CI history and not simulated numbers.

## Local development

```bash
cd dashboard
npm install
cp .env.example .env.local     # optional; the sample data works without it
npm run dev                    # http://localhost:3000
```

## Deploying to Vercel

The app lives in a subdirectory, which is the only non-default setting.

1. **Import the repo** at [vercel.com/new](https://vercel.com/new).
2. Set **Root Directory** to `dashboard`. Framework preset detects Next.js;
   leave the build and output settings alone.
3. Add environment variables (Settings → Environment Variables):

   | Name | Value | Notes |
   |---|---|---|
   | `NEXT_PUBLIC_METRICS_REPO` | `PenielShell/mini-ecu-platform` | owner/repo |
   | `NEXT_PUBLIC_METRICS_BRANCH` | `build-metrics` | optional, this is the default |
   | `GITHUB_TOKEN` | a read-only token | **only if the repo is private** |

4. Deploy.

`GITHUB_TOKEN` is read server-side only. Do not rename it with a
`NEXT_PUBLIC_` prefix: that would ship it to the browser.

Or from the CLI:

```bash
npm i -g vercel
cd dashboard && vercel        # answer "dashboard" when asked for the root
```

### Keeping it current

Page data revalidates on a 5-minute timer, so a new CI run appears within ~5
minutes without a redeploy. A push to `build-metrics` does not itself trigger a
Vercel build, which is deliberate — the data is fetched, not baked in.

## Charts

| Card | Form | Why |
|---|---|---|
| Four stat tiles | hero numbers | latest state is a value to read, not a shape to compare |
| Build time | 2-series line | change over time; total vs execution phase on one axis |
| Test duration | line per test | a regression should be attributable to a target |
| Cache hit rate | single line, 0–100 | a bounded rate reads against a fixed domain |
| Recent runs | table | the accessible read, and the relief for low-contrast series colours |

Colours are categorical slots 1–3 from the project palette, validated for
colour-vision deficiency separation and contrast in both light and dark mode.
Pass/fail never rests on colour alone — each carries a glyph and a word.
