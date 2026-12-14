#!/usr/bin/env bash
# Appends metrics records to the orphan `build-metrics` branch, which is the
# dashboard's data source.
#
#   tools/publish_metrics.sh record-a.json record-b.json ...
#
# The branch holds:
#   data/<started_ms>-<job>.json   one record per invocation
#   history.jsonl                  every record, oldest first, for the dashboard
#
# An orphan branch keeps this churn out of main's history. Requires a checkout
# with push rights (in CI: permissions: contents: write). Set PUSH=0 to commit
# to the local branch only, which is how to try it without touching the remote.
set -euo pipefail

BRANCH="${METRICS_BRANCH:-build-metrics}"
[ "$#" -gt 0 ] || { echo "usage: $0 <metrics.json>..." >&2; exit 2; }

# Resolve inputs before changing directory.
INPUTS=()
for arg in "$@"; do
  [ -f "${arg}" ] || { echo "no such file: ${arg}" >&2; exit 1; }
  INPUTS+=("$(cd "$(dirname "${arg}")" && pwd)/$(basename "${arg}")")
done

REPO_ROOT="$(git rev-parse --show-toplevel)"
WORK="$(mktemp -d)"
trap 'rm -rf "${WORK}"' EXIT

# The remote is authoritative: this branch is machine-generated, and a stale
# local copy would push a history with other runs' records missing.
git -C "${REPO_ROOT}" fetch --quiet origin "${BRANCH}" 2>/dev/null || true
if git -C "${REPO_ROOT}" rev-parse --verify --quiet "refs/remotes/origin/${BRANCH}" >/dev/null; then
  git -C "${REPO_ROOT}" worktree add --force -B "${BRANCH}" "${WORK}" "origin/${BRANCH}"
elif git -C "${REPO_ROOT}" rev-parse --verify --quiet "refs/heads/${BRANCH}" >/dev/null; then
  git -C "${REPO_ROOT}" worktree add --force "${WORK}" "${BRANCH}"
else
  git -C "${REPO_ROOT}" worktree add --force --orphan -b "${BRANCH}" "${WORK}"
fi

# This branch carries no app, so a Vercel project whose root directory is
# `dashboard` fails on it with "The specified Root Directory does not exist".
# Vercel reads vercel.json from the commit it is about to deploy, so shipping
# this file on the branch is what stops the deployment being attempted at all.
cat > "${WORK}/vercel.json" <<JSON
{
  "\$schema": "https://openapi.vercel.sh/vercel.json",
  "git": {
    "deploymentEnabled": {
      "${BRANCH}": false
    }
  }
}
JSON

cat > "${WORK}/README.md" <<MARKDOWN
# ${BRANCH}

Machine-generated. Do not edit by hand, and do not merge into \`main\`.

Written by [\`tools/publish_metrics.sh\`](../../blob/main/tools/publish_metrics.sh)
from CI, one record per Bazel invocation:

- \`data/<started_ms>-<job>.json\` — one file per invocation
- \`history.jsonl\` — all records, oldest first, rebuilt from \`data/\`
- \`vercel.json\` — disables Vercel deployments for this branch

The dashboard reads \`history.jsonl\` over HTTP. See
[\`docs/ci.md\`](../../blob/main/docs/ci.md).
MARKDOWN

mkdir -p "${WORK}/data"
for input in "${INPUTS[@]}"; do
  # Name by build start plus job, so records sort chronologically and a rerun
  # of the same job overwrites rather than duplicates.
  name="$(python3 - "${input}" <<'PY'
import json, sys, re
record = json.load(open(sys.argv[1]))
started = record.get("started_ms") or 0
job = re.sub(r"[^A-Za-z0-9_.-]", "-", str(record.get("job") or "build"))
print(f"{started}-{job}.json")
PY
)"
  cp "${input}" "${WORK}/data/${name}"
  echo "added data/${name}"
done

# Rebuild the flat history from the per-run files, so it can never drift.
python3 - "${WORK}" <<'PY'
import json, pathlib, sys

root = pathlib.Path(sys.argv[1])
records = []
for path in sorted((root / "data").glob("*.json")):
    try:
        records.append(json.loads(path.read_text()))
    except json.JSONDecodeError as exc:
        print(f"warning: skipping {path.name}: {exc}", file=sys.stderr)

records.sort(key=lambda r: (r.get("started_ms") or 0, r.get("job") or ""))
with (root / "history.jsonl").open("w") as out:
    for record in records:
        out.write(json.dumps(record, separators=(",", ":")) + "\n")
print(f"history.jsonl: {len(records)} records")
PY

cd "${WORK}"
git add -A
if git diff --cached --quiet; then
  echo "nothing to publish"
else
  git -c user.name="${GIT_AUTHOR_NAME:-ci}" \
      -c user.email="${GIT_AUTHOR_EMAIL:-ci@users.noreply.github.com}" \
      commit -q -m "build metrics: ${GITHUB_SHA:-local} (${GITHUB_RUN_ID:-manual})"
  if [ "${PUSH:-1}" = "0" ]; then
    echo "committed to local ${BRANCH} (PUSH=0, not pushed)"
  else
    git push origin "HEAD:${BRANCH}"
    echo "pushed to ${BRANCH}"
  fi
fi

git -C "${REPO_ROOT}" worktree remove --force "${WORK}" 2>/dev/null || true
