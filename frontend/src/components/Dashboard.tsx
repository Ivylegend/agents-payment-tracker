"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { Controls } from "@/components/Controls";
import { StatTiles } from "@/components/StatTiles";
import { AssetTable, Leaderboard, RecentTable } from "@/components/Tables";
import { Card, ErrorNote } from "@/components/ui";
import { CountChart, UsdChart } from "@/components/VolumeCharts";
import {
  type AssetVolume,
  fetcher,
  type Filters,
  type Overview,
  type Page,
  type PartyStat,
  query,
  type RecentPage,
  timeAgo,
  type Timeseries,
} from "@/lib/api";

// Public base URL of the API, for the OpenAPI docs link (data itself goes through /api).
const PUBLIC_API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const LIVE = { refreshInterval: 10_000, keepPreviousData: true } as const;

function useApi<T>(path: string) {
  return useSWR<T>(path, fetcher, LIVE);
}

function IngestStatus({ o }: { o?: Overview }) {
  if (!o?.indexed_through_ledger) return <span className="text-xs text-ink-3">indexer not started</span>;
  const lag = (o.chain_head_ledger ?? 0) - o.indexed_through_ledger;
  const live = lag < 30;
  return (
    <span className="inline-flex items-center gap-2 text-xs text-ink-2">
      <span className={`h-2 w-2 rounded-full ${live ? "bg-good animate-pulse" : "bg-[#fbb315]"}`} aria-hidden />
      {live ? "Live" : `Catching up · ${lag.toLocaleString()} ledgers behind`} · ledger{" "}
      <span className="num text-ink">{o.indexed_through_ledger.toLocaleString()}</span>
      {o.cursor_updated_at && <span className="text-ink-3">· updated {timeAgo(o.cursor_updated_at)}</span>}
    </span>
  );
}

export default function Dashboard() {
  const [filters, setFilters] = useState<Filters>({ network: "testnet", protocols: ["x402", "mpp"], range: "7d" });
  const hourly = filters.range === "24h";
  const q = query(filters);

  const overview = useApi<Overview>(`/stats/overview?${q}`);
  const series = useApi<Timeseries>(`/stats/timeseries?${query(filters, { interval: hourly ? "hour" : "day" })}`);
  const merchants = useApi<Page<PartyStat>>(`/merchants/top?${query(filters, { limit: 8 })}`);
  const payers = useApi<Page<PartyStat>>(`/payers/top?${query(filters, { limit: 8 })}`);
  const assets = useApi<AssetVolume[]>(`/assets/breakdown?${q}`);
  const recent = useSWR<RecentPage>(`/payments/recent?${query(filters, { limit: 20 })}`, fetcher, {
    refreshInterval: 5_000,
    keepPreviousData: true,
  });

  return (
    <main className="mx-auto max-w-7xl space-y-4 px-4 py-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Agent Payments Tracker</h1>
          <p className="mt-1 text-sm text-ink-2">
            x402 and MPP machine payments settled on Stellar, indexed from the chain.{" "}
            <IngestStatus o={overview.data} />
          </p>
        </div>
        <Controls filters={filters} onChange={setFilters} />
      </header>

      {overview.error ? <ErrorNote error={overview.error} /> : overview.data && <StatTiles o={overview.data} />}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Payments over time" subtitle={`per ${hourly ? "hour" : "day"}, stacked by protocol`}>
          {series.data && <CountChart buckets={series.data.buckets} hourly={hourly} />}
        </Card>
        <Card title="Stablecoin volume over time" subtitle={`USD per ${hourly ? "hour" : "day"}`}>
          {series.data && <UsdChart buckets={series.data.buckets} hourly={hourly} />}
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Top merchants" subtitle={merchants.data ? `${merchants.data.total} payees · ranked by USD volume` : ""}>
          {merchants.error ? <ErrorNote error={merchants.error} /> : merchants.data && (
            <Leaderboard page={merchants.data} network={filters.network} counterpartyLabel="Agents" />
          )}
        </Card>
        <Card title="Top agents" subtitle={payers.data ? `${payers.data.total} payers · ranked by USD volume` : ""}>
          {payers.error ? <ErrorNote error={payers.error} /> : payers.data && (
            <Leaderboard page={payers.data} network={filters.network} counterpartyLabel="Merchants" />
          )}
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Assets" subtitle="payments and volume per token">
          {assets.data && <AssetTable rows={assets.data} network={filters.network} />}
        </Card>
        <div className="lg:col-span-2">
          <Card title="Recent payments" subtitle="refreshes every 5s · hover a row to see why it got its label">
            {recent.error ? <ErrorNote error={recent.error} /> : recent.data && (
              <RecentTable rows={recent.data.items} network={filters.network} />
            )}
          </Card>
        </div>
      </div>

      <footer className="pb-6 pt-2 text-xs text-ink-3">
        &ldquo;Unattributed&rdquo; = a sponsored SEP-41 transfer with the x402/MPP shape whose facilitator is not in
        the registry. x402 and MPP charge are not distinguishable on-chain without it. See{" "}
        <Link className="underline hover:text-ink" href="/api/registry?network=testnet">registry</Link> and docs/PAYMENT_FORMAT.md.
        API docs: <a className="underline hover:text-ink" href={`${PUBLIC_API_URL}/docs`}>/docs</a>.
      </footer>
    </main>
  );
}
