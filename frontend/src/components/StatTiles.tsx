import { fmtNum, type Overview, PROTOCOLS, PROTOCOL_COLOR, PROTOCOL_LABEL } from "@/lib/api";

function Tile({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-xl border border-line bg-surface-1 p-4">
      <p className="text-xs text-ink-2">{label}</p>
      <p className="num mt-1 text-2xl font-semibold text-ink">{value}</p>
      {hint && <p className="mt-1 text-xs text-ink-3">{hint}</p>}
    </div>
  );
}

export function StatTiles({ o }: { o: Overview }) {
  const total = o.payments || 1;
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
      <Tile label="Payments" value={fmtNum(o.payments, 0)} />
      <Tile label="Stablecoin volume" value={`$${fmtNum(o.usd_volume)}`} hint="USDC, USDT0 & other USD stablecoins" />
      <Tile label="Paying agents" value={fmtNum(o.unique_payers, 0)} hint="unique payer addresses" />
      <Tile label="Merchants" value={fmtNum(o.unique_merchants, 0)} hint="unique payee addresses" />
      <div className="col-span-2 rounded-xl border border-line bg-surface-1 p-4 lg:col-span-1">
        <p className="text-xs text-ink-2">By protocol</p>
        <div className="mt-2 flex h-2 gap-[2px] overflow-hidden rounded-full" role="img" aria-label="Protocol split">
          {PROTOCOLS.map((p) =>
            o.by_protocol[p] ? (
              <span key={p} style={{ width: `${(100 * (o.by_protocol[p] ?? 0)) / total}%`, background: PROTOCOL_COLOR[p] }} />
            ) : null,
          )}
        </div>
        <ul className="mt-2 space-y-0.5 text-xs">
          {PROTOCOLS.map((p) => (
            <li key={p} className="flex justify-between text-ink-2">
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full" style={{ background: PROTOCOL_COLOR[p] }} />
                {PROTOCOL_LABEL[p]}
              </span>
              <span className="num text-ink">{fmtNum(o.by_protocol[p] ?? 0, 0)}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
