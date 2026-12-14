/** Shape of one record written by tools/build_metrics.py. */
export type TestRecord = {
  label: string;
  status: string;
  duration_ms: number;
  run_count: number;
  cached_runs: number;
  attempts: number;
};

export type BuildRecord = {
  invocation_id: string | null;
  command: string | null;
  bazel_version: string | null;
  started_ms: number | null;
  finished_ms: number | null;
  success: boolean | null;
  exit_code: string | null;
  configs: string[];
  wall_time_ms: number | null;
  cpu_time_ms: number | null;
  analysis_phase_ms: number | null;
  execution_phase_ms: number | null;
  critical_path_s: number | null;
  actions_executed: number;
  action_cache_hits: number;
  action_cache_misses: number;
  runners: Record<string, number>;
  tests: TestRecord[];
  tests_total: number;
  tests_passed: number;
  tests_failed: number;
  test_duration_ms: number;
  cache_hits: number;
  cacheable_actions: number;
  cache_hit_rate: number | null;
  elapsed_ms: number | null;
  commit?: string;
  branch?: string;
  run_id?: string;
  job?: string;
};

const REPO = process.env.NEXT_PUBLIC_METRICS_REPO ?? "";
const BRANCH = process.env.NEXT_PUBLIC_METRICS_BRANCH ?? "build-metrics";

export type HistoryResult = {
  records: BuildRecord[];
  source: "github" | "sample" | "empty";
  error?: string;
};

function parseJsonl(text: string): BuildRecord[] {
  const records: BuildRecord[] = [];
  for (const line of text.split("\n")) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    try {
      records.push(JSON.parse(trimmed) as BuildRecord);
    } catch {
      // A partially-written line is skipped rather than failing the page.
    }
  }
  return records.sort((a, b) => (a.started_ms ?? 0) - (b.started_ms ?? 0));
}

/**
 * Loads history.jsonl from the metrics branch. Falls back to the bundled
 * sample so the dashboard renders before CI has ever published, and so local
 * development needs no network or token.
 */
export async function loadHistory(): Promise<HistoryResult> {
  if (!REPO) {
    return { ...(await loadSample()), error: "NEXT_PUBLIC_METRICS_REPO is not set" };
  }

  const url = `https://raw.githubusercontent.com/${REPO}/${BRANCH}/history.jsonl`;
  const headers: Record<string, string> = {};
  // Private repos need a token; public ones must not send one.
  if (process.env.GITHUB_TOKEN) {
    headers.Authorization = `Bearer ${process.env.GITHUB_TOKEN}`;
  }

  try {
    const response = await fetch(url, {
      headers,
      // Re-check every 5 minutes rather than on every request.
      next: { revalidate: 300 },
    });
    if (!response.ok) {
      return {
        ...(await loadSample()),
        error: `${url} returned ${response.status}`,
      };
    }
    const records = parseJsonl(await response.text());
    if (records.length === 0) {
      return { ...(await loadSample()), error: "metrics branch is empty" };
    }
    return { records, source: "github" };
  } catch (cause) {
    return {
      ...(await loadSample()),
      error: cause instanceof Error ? cause.message : String(cause),
    };
  }
}

async function loadSample(): Promise<HistoryResult> {
  // The JSON literal's inferred type is narrower than BuildRecord (optional
  // runner keys differ per record), so it goes through unknown.
  const sample = (await import("./sample-history.json"))
    .default as unknown as BuildRecord[];
  return { records: sample, source: "sample" };
}

/** Short label for a run on a chart axis. */
export function runLabel(record: BuildRecord): string {
  if (record.commit) return record.commit.slice(0, 7);
  if (record.started_ms) {
    return new Date(record.started_ms).toISOString().slice(5, 16).replace("T", " ");
  }
  return record.invocation_id?.slice(0, 7) ?? "?";
}

export function formatMs(ms: number | null | undefined): string {
  if (ms == null) return "—";
  if (ms < 1000) return `${Math.round(ms)}ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)}s`;
  const minutes = Math.floor(ms / 60_000);
  return `${minutes}m ${Math.round((ms % 60_000) / 1000)}s`;
}

/** Short test name: //tests:sweep_test -> sweep_test. */
export function shortLabel(label: string): string {
  return label.split(":").pop() ?? label;
}
