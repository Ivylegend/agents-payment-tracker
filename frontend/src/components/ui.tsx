import type { ReactNode } from "react";
import { type Network, type Protocol, PROTOCOL_COLOR, PROTOCOL_LABEL, explorerAccount, short } from "@/lib/api";

export function Card({ title, subtitle, children, right }: {
  title: string;
  subtitle?: ReactNode;
  children: ReactNode;
  right?: ReactNode;
}) {
  return (
    <section className="rounded-xl border border-line bg-surface-1 p-4">
      <header className="mb-3 flex items-start justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-ink">{title}</h2>
          {subtitle && <p className="mt-0.5 text-xs text-ink-3">{subtitle}</p>}
        </div>
        {right}
      </header>
      {children}
    </section>
  );
}

export function ProtocolBadge({ p }: { p: Protocol }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-line px-2 py-0.5 text-xs text-ink-2">
      <span className="h-2 w-2 rounded-full" style={{ background: PROTOCOL_COLOR[p] }} aria-hidden />
      {PROTOCOL_LABEL[p]}
    </span>
  );
}

export function Addr({ network, address, label }: { network: Network; address: string; label?: string | null }) {
  return (
    <a
      href={explorerAccount(network, address)}
      target="_blank"
      rel="noreferrer"
      title={address}
      className="font-mono text-xs text-ink hover:text-accent hover:underline"
    >
      {label ? (
        <>
          <span className="font-sans">{label}</span> <span className="text-ink-3">{short(address)}</span>
        </>
      ) : (
        short(address)
      )}
    </a>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="py-8 text-center text-sm text-ink-3">{children}</p>;
}

export function ErrorNote({ error }: { error: unknown }) {
  return <p className="py-4 text-sm text-[#eb6263]">Could not load: {String((error as Error)?.message ?? error)}</p>;
}
