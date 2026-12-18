"use client";

import { type Filters, type Network, PROTOCOLS, PROTOCOL_COLOR, PROTOCOL_LABEL, type Range } from "@/lib/api";

function Seg<T extends string>({ value, options, onChange, label }: {
  value: T;
  options: { v: T; label: string }[];
  onChange: (v: T) => void;
  label: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-lg border border-line bg-surface-1 p-0.5">
      {options.map((o) => (
        <button
          key={o.v}
          role="radio"
          aria-checked={value === o.v}
          onClick={() => onChange(o.v)}
          className={`rounded-md px-3 py-1 text-xs font-medium transition ${
            value === o.v ? "bg-surface-2 text-ink" : "text-ink-2 hover:text-ink"
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Controls({ filters, onChange }: { filters: Filters; onChange: (f: Filters) => void }) {
  const toggleProtocol = (p: (typeof PROTOCOLS)[number]) => {
    const has = filters.protocols.includes(p);
    onChange({ ...filters, protocols: has ? filters.protocols.filter((x) => x !== p) : [...filters.protocols, p] });
  };
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Seg<Network>
        label="Network"
        value={filters.network}
        onChange={(network) => onChange({ ...filters, network })}
        options={[
          { v: "testnet", label: "Testnet" },
          { v: "mainnet", label: "Mainnet" },
        ]}
      />
      <Seg<Range>
        label="Time range"
        value={filters.range}
        onChange={(range) => onChange({ ...filters, range })}
        options={[
          { v: "24h", label: "24h" },
          { v: "7d", label: "7d" },
          { v: "30d", label: "30d" },
          { v: "all", label: "All" },
        ]}
      />
      <div className="inline-flex items-center gap-1" aria-label="Protocol filter">
        {PROTOCOLS.map((p) => {
          const on = filters.protocols.length === 0 || filters.protocols.includes(p);
          return (
            <button
              key={p}
              aria-pressed={filters.protocols.includes(p)}
              onClick={() => toggleProtocol(p)}
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs transition ${
                on ? "border-line text-ink" : "border-transparent text-ink-3"
              }`}
            >
              <span className="h-2 w-2 rounded-full" style={{ background: on ? PROTOCOL_COLOR[p] : "var(--border)" }} />
              {PROTOCOL_LABEL[p]}
            </button>
          );
        })}
        {filters.protocols.length > 0 && (
          <button onClick={() => onChange({ ...filters, protocols: [] })} className="px-1 text-xs text-ink-3 hover:text-ink">
            reset
          </button>
        )}
      </div>
    </div>
  );
}
