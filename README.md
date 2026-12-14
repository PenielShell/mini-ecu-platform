# build-metrics

Machine-generated. Do not edit by hand, and do not merge into `main`.

Written by [`tools/publish_metrics.sh`](../../blob/main/tools/publish_metrics.sh)
from CI, one record per Bazel invocation:

- `data/<started_ms>-<job>.json` — one file per invocation
- `history.jsonl` — all records, oldest first, rebuilt from `data/`
- `vercel.json` — disables Vercel deployments for this branch

The dashboard reads `history.jsonl` over HTTP. See
[`docs/ci.md`](../../blob/main/docs/ci.md).
