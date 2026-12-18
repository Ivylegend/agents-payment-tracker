import { Addr, Empty, ProtocolBadge } from "@/components/ui";
import { type AssetVolume, fmtNum, type Network, type Page, type PartyStat, type Payment, short, timeAgo } from "@/lib/api";

const th = "pb-2 text-left text-xs font-medium text-ink-3";
const td = "py-1.5 text-xs text-ink";

export function Leaderboard({ page, network, counterpartyLabel }: {
  page: Page<PartyStat>;
  network: Network;
  counterpartyLabel: string;
}) {
  if (!page.items.length) return <Empty>No payments in this range yet.</Empty>;
  return (
    <table className="w-full">
      <thead>
        <tr>
          <th className={th}>#</th>
          <th className={th}>Address</th>
          <th className={`${th} text-right`}>Payments</th>
          <th className={`${th} text-right`}>USD vol.</th>
          <th className={`${th} text-right`}>{counterpartyLabel}</th>
          <th className={`${th} pl-3`}>Protocol</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-line">
        {page.items.map((r, i) => (
          <tr key={r.address}>
            <td className={`${td} text-ink-3`}>{page.offset + i + 1}</td>
            <td className={td}>
              <Addr network={network} address={r.address} label={r.label} />
            </td>
            <td className={`${td} num text-right`}>{fmtNum(r.count, 0)}</td>
            <td className={`${td} num text-right`}>${fmtNum(r.usd_volume)}</td>
            <td className={`${td} num text-right`}>{fmtNum(r.counterparties, 0)}</td>
            <td className={`${td} pl-3`}>
              <span className="flex flex-wrap gap-1">
                {r.protocols.map((p) => (
                  <ProtocolBadge key={p} p={p} />
                ))}
              </span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function AssetTable({ rows, network }: { rows: AssetVolume[]; network: Network }) {
  if (!rows.length) return <Empty>No assets yet.</Empty>;
  const max = Math.max(...rows.map((r) => r.count));
  return (
    <table className="w-full">
      <thead>
        <tr>
          <th className={th}>Asset</th>
          <th className={th}>Payments</th>
          <th className={`${th} text-right`}>Volume</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-line">
        {rows.map((r) => (
          <tr key={r.token_contract}>
            <td className={td}>
              <span className="font-medium">{r.asset_code}</span>{" "}
              <Addr network={network} address={r.token_contract} />
            </td>
            <td className={`${td} w-1/2`}>
              <div className="flex items-center gap-2">
                <div className="h-2 flex-1 rounded-full bg-surface-2">
                  <div className="h-2 rounded-full bg-[var(--series-1)]" style={{ width: `${(100 * r.count) / max}%` }} />
                </div>
                <span className="num w-12 text-right">{fmtNum(r.count, 0)}</span>
              </div>
            </td>
            <td className={`${td} num text-right`}>
              {fmtNum(r.volume)} {r.asset_code}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function RecentTable({ rows, network }: { rows: Payment[]; network: Network }) {
  if (!rows.length) return <Empty>No payments yet. Run the sample-traffic script to create some on testnet.</Empty>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[760px]">
        <thead>
          <tr>
            <th className={th}>When</th>
            <th className={th}>Protocol</th>
            <th className={th}>Agent (payer)</th>
            <th className={th}>Merchant (payee)</th>
            <th className={`${th} text-right`}>Amount</th>
            <th className={`${th} pl-3`}>Tx</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {rows.map((r) => (
            <tr key={r.id} title={r.attribution}>
              <td className={`${td} text-ink-2`} title={r.created_at}>
                {timeAgo(r.created_at)}
              </td>
              <td className={td}>
                <ProtocolBadge p={r.protocol} />
                {r.kind !== "sponsored_transfer" && <span className="ml-1 text-ink-3">{r.kind.replace("_", " ")}</span>}
              </td>
              <td className={td}>
                <Addr network={network} address={r.payer} />
              </td>
              <td className={td}>
                <Addr network={network} address={r.payee} label={r.payee_label} />
              </td>
              <td className={`${td} num text-right`}>
                {fmtNum(r.amount, 7)} <span className="text-ink-2">{r.asset_code}</span>
              </td>
              <td className={`${td} pl-3`}>
                <a href={r.explorer_url} target="_blank" rel="noreferrer" className="font-mono text-accent hover:underline">
                  {short(r.tx_hash)} ↗
                </a>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
