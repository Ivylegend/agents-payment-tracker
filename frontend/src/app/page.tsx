import { Suspense } from "react";
import Dashboard from "@/components/Dashboard";

export default function Home() {
  // The dashboard is fully client-side and time-relative ("last 7d"), so it streams in.
  return (
    <Suspense fallback={<p className="p-8 text-sm text-ink-3">Loading…</p>}>
      <Dashboard />
    </Suspense>
  );
}
