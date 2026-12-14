"use client";

import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

/** One row per build, already flattened by the server component. */
export type Point = {
  run: string;
  [key: string]: string | number | null;
};

export type SeriesSpec = {
  key: string;
  name: string;
  color: string;
};

/** Formatters live client-side and are chosen by name: a server component
    cannot pass a function across the boundary. */
export type Format = "ms" | "percent";

const FORMATTERS: Record<Format, (value: number) => string> = {
  ms: (value) => {
    if (value < 1000) return `${Math.round(value)}ms`;
    if (value < 60_000) return `${(value / 1000).toFixed(1)}s`;
    const minutes = Math.floor(value / 60_000);
    return `${minutes}m ${Math.round((value % 60_000) / 1000)}s`;
  },
  percent: (value) => `${Math.round(value)}%`,
};

const AXIS = "var(--axis)";
const GRID = "var(--grid)";
const INK_2 = "var(--text-secondary)";

/** Recharts 3 no longer exports a usable public type for tooltip content, so
    the slice of the injected props this tooltip reads is declared here. */
type TooltipEntry = {
  dataKey?: string | number;
  name?: string;
  value?: number | null;
  color?: string;
};

type ChartTooltipProps = {
  active?: boolean;
  payload?: TooltipEntry[];
  label?: string | number;
};

function ChartTooltip({
  active,
  payload,
  label,
  unit,
}: ChartTooltipProps & { unit: (value: number) => string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="tooltip">
      <div className="tooltip-title">{label}</div>
      {payload.map((entry) => (
        <div className="tooltip-row" key={entry.dataKey as string}>
          <span className="swatch" style={{ background: entry.color }} />
          <span>{entry.name}</span>
          <strong style={{ marginLeft: "auto" }}>
            {entry.value == null ? "—" : unit(entry.value)}
          </strong>
        </div>
      ))}
    </div>
  );
}

export function TrendChart({
  data,
  series,
  format,
  domain,
}: {
  data: Point[];
  series: SeriesSpec[];
  format: Format;
  domain?: [number | "auto", number | "auto"];
}) {
  const unit = FORMATTERS[format];
  return (
    <>
      {/* A legend whenever there are 2+ series, so identity is never colour
          alone. One series needs none: the card title names it. */}
      {series.length > 1 && (
        <div className="legend">
          {series.map((spec) => (
            <span key={spec.key}>
              <span className="swatch" style={{ background: spec.color }} />
              {spec.name}
            </span>
          ))}
        </div>
      )}
      <ResponsiveContainer width="100%" height={230}>
        <LineChart data={data} margin={{ top: 8, right: 16, bottom: 4, left: 4 }}>
          <CartesianGrid stroke={GRID} strokeDasharray="0" vertical={false} />
          <XAxis
            dataKey="run"
            stroke={AXIS}
            tick={{ fill: INK_2, fontSize: 11 }}
            tickLine={false}
            interval="preserveStartEnd"
            minTickGap={24}
          />
          <YAxis
            stroke={AXIS}
            tick={{ fill: INK_2, fontSize: 11 }}
            tickLine={false}
            axisLine={false}
            width={56}
            domain={domain ?? ["auto", "auto"]}
            tickFormatter={(value: number) => unit(value)}
          />
          {/* Crosshair plus tooltip: the default hover layer for a line chart. */}
          <Tooltip
            cursor={{ stroke: AXIS, strokeWidth: 1 }}
            content={(props) => (
              <ChartTooltip
                {...(props as unknown as ChartTooltipProps)}
                unit={unit}
              />
            )}
          />
          {series.map((spec) => (
            <Line
              key={spec.key}
              type="monotone"
              dataKey={spec.key}
              name={spec.name}
              stroke={spec.color}
              strokeWidth={2}
              dot={{ r: 2.5, strokeWidth: 0, fill: spec.color }}
              activeDot={{ r: 4.5, strokeWidth: 2, stroke: "var(--surface-1)" }}
              connectNulls
              isAnimationActive={false}
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </>
  );
}
