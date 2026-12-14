import { TrendChart, type Point, type SeriesSpec } from "@/components/Charts";
import { ThemeToggle } from "@/components/ThemeToggle";
import {
  formatMs,
  loadHistory,
  runLabel,
  shortLabel,
  type BuildRecord,
} from "@/lib/metrics";

// Rebuild at most every 5 minutes; the fetch itself also revalidates.
export const revalidate = 300;

const SERIES_COLORS = ["var(--series-1)", "var(--series-2)", "var(--series-3)"];

function buildTimePoints(records: BuildRecord[]): Point[] {
  return records.map((record) => ({
    run: runLabel(record),
    elapsed: record.elapsed_ms,
    execution: record.execution_phase_ms,
  }));
}

function cachePoints(records: BuildRecord[]): Point[] {
  return records.map((record) => ({
    run: runLabel(record),
    // Percent reads better on an axis than a 0-1 fraction.
    rate: record.cache_hit_rate == null ? null : record.cache_hit_rate * 100,
  }));
}

/** One series per test label, so a slow test is attributable. */
function testSeries(records: BuildRecord[]): {
  points: Point[];
  series: SeriesSpec[];
} {
  const labels = Array.from(
    new Set(records.flatMap((record) => record.tests.map((test) => test.label))),
  ).sort();

  // Categorical slots are assigned in fixed order and never cycled: past three
  // tests the rest fold into "Other" rather than inventing a fourth hue.
  const charted = labels.slice(0, SERIES_COLORS.length);
  const overflow = labels.slice(SERIES_COLORS.length);

  const series: SeriesSpec[] = charted.map((label, index) => ({
    key: label,
    name: shortLabel(label),
    color: SERIES_COLORS[index],
  }));
  if (overflow.length > 0) {
    series.push({
      key: "__other__",
      name: `Other (${overflow.length})`,
      color: "var(--text-secondary)",
    });
  }

  const points = records.map((record) => {
    const point: Point = { run: runLabel(record) };
    const byLabel = new Map(record.tests.map((test) => [test.label, test]));
    for (const label of charted) {
      point[label] = byLabel.get(label)?.duration_ms ?? null;
    }
    if (overflow.length > 0) {
      point.__other__ = overflow.reduce(
        (total, label) => total + (byLabel.get(label)?.duration_ms ?? 0),
        0,
      );
    }
    return point;
  });

  return { points, series };
}

function Tile({
  label,
  value,
  note,
}: {
  label: string;
  value: string;
  note?: string;
}) {
  return (
    <div className="card">
      <div className="tile-label">{label}</div>
      <div className="tile-value">{value}</div>
      {note && <div className="tile-note">{note}</div>}
    </div>
  );
}

function Status({ ok }: { ok: boolean | null }) {
  // Glyph + word, so the state never rests on colour alone.
  return ok ? (
    <span className="status status-pass">✓ passed</span>
  ) : (
    <span className="status status-fail">✕ failed</span>
  );
}

export default async function Page() {
  const { records, source, error } = await loadHistory();
  const latest = records[records.length - 1];
  const { points: testPoints, series: testSpecs } = testSeries(records);

  const failures = records.filter((record) => record.success === false).length;
  const recent = [...records].reverse().slice(0, 12);

  return (
    <main>
      <div
        style={{
          display: "flex",
          alignItems: "flex-start",
          justifyContent: "space-between",
          gap: 16,
        }}
      >
        <div>
          <h1>mini-ecu-platform · build metrics</h1>
          <p className="subtitle">
            Bazel build time, test results and cache hits, per CI run.
          </p>
        </div>
        <ThemeToggle />
      </div>

      {source !== "github" && (
        <div className="notice">
          <strong>Showing bundled sample data</strong> — {records.length} real
          local runs captured on 2026-12-14, not CI history.
          {error ? ` Reason: ${error}.` : ""} Once CI pushes to the metrics
          branch, this page reads that instead.
        </div>
      )}

      {latest && (
        <div className="tiles">
          <Tile
            label="Latest build"
            value={formatMs(latest.elapsed_ms)}
            note={`${latest.actions_executed} actions · ${
              latest.command ?? "build"
            }`}
          />
          <Tile
            label="Tests"
            value={`${latest.tests_passed}/${latest.tests_total}`}
            note={
              latest.tests_failed > 0
                ? `${latest.tests_failed} failing`
                : "all passing"
            }
          />
          <Tile
            label="Cache hit rate"
            value={
              latest.cache_hit_rate == null
                ? "—"
                : `${Math.round(latest.cache_hit_rate * 100)}%`
            }
            note={`${latest.cache_hits} of ${latest.cacheable_actions} cacheable`}
          />
          <Tile
            label="Failed runs"
            value={`${failures}`}
            note={`of ${records.length} recorded`}
          />
        </div>
      )}

      <div className="card">
        <div className="card-head">
          <h2>Build time</h2>
          <p>
            Wall clock from invocation to finish, against time spent in the
            execution phase.
          </p>
        </div>
        <TrendChart
          data={buildTimePoints(records)}
          format="ms"
          series={[
            { key: "elapsed", name: "Total elapsed", color: SERIES_COLORS[0] },
            { key: "execution", name: "Execution phase", color: SERIES_COLORS[1] },
          ]}
        />
      </div>

      <div className="card">
        <div className="card-head">
          <h2>Test duration</h2>
          <p>Per-target wall time. A cached test reports its original duration.</p>
        </div>
        <TrendChart data={testPoints} series={testSpecs} format="ms" />
      </div>

      <div className="card">
        <div className="card-head">
          <h2>Cache hit rate</h2>
          <p>
            Share of cacheable actions served from the disk or remote cache.
            Internal bookkeeping actions are excluded.
          </p>
        </div>
        <TrendChart
          data={cachePoints(records)}
          format="percent"
          domain={[0, 100]}
          series={[{ key: "rate", name: "Hit rate", color: SERIES_COLORS[0] }]}
        />
      </div>

      {/* The table view is the relief for sub-3:1 series colours on the light
          surface, and the accessible read of the same data. */}
      <div className="card">
        <div className="card-head">
          <h2>Recent runs</h2>
          <p>Newest first.</p>
        </div>
        <table>
          <thead>
            <tr>
              <th>Commit</th>
              <th>Job</th>
              <th>Result</th>
              <th>Tests</th>
              <th>Build</th>
              <th>Tests time</th>
              <th>Cache</th>
            </tr>
          </thead>
          <tbody>
            {recent.map((record) => (
              <tr key={`${record.invocation_id}-${record.job ?? ""}`}>
                <td className="mono">{runLabel(record)}</td>
                <td>{record.job ?? "—"}</td>
                <td>
                  <Status ok={record.success} />
                </td>
                <td>
                  {record.tests_passed}/{record.tests_total}
                </td>
                <td>{formatMs(record.elapsed_ms)}</td>
                <td>{formatMs(record.test_duration_ms)}</td>
                <td>
                  {record.cache_hit_rate == null
                    ? "—"
                    : `${Math.round(record.cache_hit_rate * 100)}%`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </main>
  );
}
