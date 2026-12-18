"use client";

import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { fmtNum, PROTOCOLS, PROTOCOL_COLOR, PROTOCOL_LABEL, type TimeBucket } from "@/lib/api";

const axis = { stroke: "var(--text-tertiary)", fontSize: 11, tickLine: false, axisLine: false } as const;

function fmtTs(ts: string, hourly: boolean) {
  const d = new Date(ts);
  return hourly
    ? d.toLocaleString("en-US", { month: "short", day: "numeric", hour: "2-digit" })
    : d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

function TipBox({ title, rows }: { title: string; rows: [string, string, string?][] }) {
  return (
    <div className="rounded-lg border border-line bg-surface-2 px-3 py-2 text-xs shadow-lg">
      <p className="mb-1 text-ink-2">{title}</p>
      {rows.map(([k, v, c]) => (
        <p key={k} className="flex items-center justify-between gap-4 text-ink">
          <span className="inline-flex items-center gap-1.5">
            {c && <span className="h-2 w-2 rounded-full" style={{ background: c }} />}
            {k}
          </span>
          <span className="num">{v}</span>
        </p>
      ))}
    </div>
  );
}

/** Payment count per bucket, stacked by protocol. */
export function CountChart({ buckets, hourly }: { buckets: TimeBucket[]; hourly: boolean }) {
  const data = buckets.map((b) => ({ ts: b.ts, ...b.by_protocol }));
  const present = PROTOCOLS.filter((p) => buckets.some((b) => b.by_protocol[p]));
  return (
    <ResponsiveContainer width="100%" height={220}>
      <BarChart data={data} margin={{ top: 8, right: 8, left: -12, bottom: 0 }} barCategoryGap={2}>
        <CartesianGrid vertical={false} stroke="var(--border)" strokeDasharray="2 4" />
        <XAxis dataKey="ts" tickFormatter={(t) => fmtTs(t, hourly)} {...axis} minTickGap={24} />
        <YAxis allowDecimals={false} {...axis} width={44} />
        <Tooltip
          cursor={{ fill: "var(--surface-2)" }}
          content={({ active, payload, label }) =>
            active && payload?.length ? (
              <TipBox
                title={fmtTs(String(label), hourly)}
                rows={present.map((p) => [PROTOCOL_LABEL[p], fmtNum(Number(payload[0].payload[p] ?? 0), 0), PROTOCOL_COLOR[p]])}
              />
            ) : null
          }
        />
        {present.map((p, i) => (
          <Bar
            key={p}
            dataKey={p}
            stackId="a"
            fill={PROTOCOL_COLOR[p]}
            stroke="var(--surface-1)"
            strokeWidth={1}
            radius={i === present.length - 1 ? [4, 4, 0, 0] : 0}
            isAnimationActive={false}
          />
        ))}
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Stablecoin (USD) volume per bucket: a separate chart, never a second axis. */
export function UsdChart({ buckets, hourly }: { buckets: TimeBucket[]; hourly: boolean }) {
  const data = buckets.map((b) => ({ ts: b.ts, usd: Number(b.usd_volume) }));
  return (
    <ResponsiveContainer width="100%" height={220}>
      <BarChart data={data} margin={{ top: 8, right: 8, left: -4, bottom: 0 }} barCategoryGap={2}>
        <CartesianGrid vertical={false} stroke="var(--border)" strokeDasharray="2 4" />
        <XAxis dataKey="ts" tickFormatter={(t) => fmtTs(t, hourly)} {...axis} minTickGap={24} />
        <YAxis {...axis} width={52} tickFormatter={(v) => `$${fmtNum(v)}`} />
        <Tooltip
          cursor={{ fill: "var(--surface-2)" }}
          content={({ active, payload, label }) =>
            active && payload?.length ? (
              <TipBox title={fmtTs(String(label), hourly)} rows={[["USD volume", `$${fmtNum(Number(payload[0].value), 4)}`]]} />
            ) : null
          }
        />
        <Bar dataKey="usd" fill="var(--series-1)" radius={[4, 4, 0, 0]} isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
  );
}
