export type Network = "testnet" | "mainnet";
export type Protocol = "x402" | "mpp" | "unknown";
export type Range = "24h" | "7d" | "30d" | "all";

export interface Overview {
  network: Network;
  payments: number;
  by_protocol: Partial<Record<Protocol, number>>;
  usd_volume: string;
  unique_payers: number;
  unique_merchants: number;
  first_payment_at: string | null;
  last_payment_at: string | null;
  indexed_through_ledger: number | null;
  chain_head_ledger: number | null;
  cursor_updated_at: string | null;
}

export interface TimeBucket {
  ts: string;
  count: number;
  usd_volume: string;
  by_protocol: Partial<Record<Protocol, number>>;
}

export interface PartyStat {
  address: string;
  label: string | null;
  count: number;
  usd_volume: string;
  counterparties: number;
  protocols: Protocol[];
  last_seen: string;
}

export interface Page<T> {
  items: T[];
  limit: number;
  offset: number;
  total: number;
}

export interface AssetVolume {
  asset_code: string;
  token_contract: string;
  count: number;
  volume: string;
}

export interface Payment {
  id: number;
  tx_hash: string;
  ledger: number;
  created_at: string;
  protocol: Protocol;
  kind: string;
  payer: string;
  payee: string;
  payee_label: string | null;
  asset_code: string;
  token_contract: string;
  amount: string;
  submitter: string;
  attribution: string;
  explorer_url: string;
}

export interface RecentPage {
  items: Payment[];
  next_cursor: number | null;
}

export interface Filters {
  network: Network;
  protocols: Protocol[]; // empty = all
  range: Range;
}

const RANGE_HOURS: Record<Range, number | null> = { "24h": 24, "7d": 24 * 7, "30d": 24 * 30, all: null };

export function query(f: Filters, extra: Record<string, string | number | undefined> = {}): string {
  const p = new URLSearchParams({ network: f.network });
  f.protocols.forEach((x) => p.append("protocol", x));
  const hours = RANGE_HOURS[f.range];
  if (hours) {
    // Round to the minute so SWR keys are stable between renders.
    const since = new Date(Math.floor((Date.now() - hours * 3600_000) / 60_000) * 60_000);
    p.set("since", since.toISOString());
  }
  for (const [k, v] of Object.entries(extra)) if (v !== undefined) p.set(k, String(v));
  return p.toString();
}

export async function fetcher<T>(path: string): Promise<T> {
  const res = await fetch(`/api${path}`);
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return (await res.json()) as T;
}

export const explorerAccount = (network: Network, addr: string) =>
  `https://stellar.expert/explorer/${network === "mainnet" ? "public" : "testnet"}/${
    addr.startsWith("C") ? "contract" : "account"
  }/${addr}`;

export const short = (a: string) => `${a.slice(0, 4)}…${a.slice(-4)}`;

export function fmtNum(v: string | number, maxFrac = 2): string {
  const n = typeof v === "string" ? Number(v) : v;
  if (!Number.isFinite(n)) return String(v);
  if (n !== 0 && Math.abs(n) < 0.01) return n.toPrecision(2);
  return n.toLocaleString("en-US", { maximumFractionDigits: maxFrac });
}

export function timeAgo(iso: string): string {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return `${Math.floor(s)}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

// Categorical slots in fixed order (dataviz reference palette, dark steps). Color follows the
// protocol, never its rank. "unknown" is a neutral, not a series hue.
export const PROTOCOL_COLOR: Record<Protocol, string> = {
  x402: "var(--series-1)",
  mpp: "var(--series-2)",
  unknown: "var(--series-neutral)",
};
export const PROTOCOL_LABEL: Record<Protocol, string> = { x402: "x402", mpp: "MPP", unknown: "Unattributed" };
export const PROTOCOLS: Protocol[] = ["x402", "mpp", "unknown"];

export interface Timeseries {
  network: Network;
  interval: "hour" | "day";
  buckets: TimeBucket[];
}
