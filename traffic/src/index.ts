// Generate real x402 + MPP payments on Stellar testnet and register the sample
// facilitator/merchants with the tracker so the payments get the right protocol label.
//
//   npm run traffic -- [--x402 N] [--mpp N] [--api http://localhost:8000]
//
// Env: TRACKER_API (default http://localhost:8000), ADMIN_TOKEN (for POST /registry).
import { parseArgs } from "node:util";
import { type Accounts, loadAccounts } from "./accounts.js";
import { runMpp } from "./mpp.js";
import { runX402 } from "./x402.js";

const log = (m: string) => console.log(`[traffic] ${m}`);

async function register(api: string, token: string | undefined, acc: Accounts): Promise<void> {
  if (!token) {
    log("ADMIN_TOKEN not set: skipping registry; payments will show as protocol=unknown");
    return;
  }
  const entries = [
    { address: acc.x402Facilitator.publicKey(), role: "facilitator", protocol: "x402", label: "sample-traffic x402 facilitator" },
    { address: acc.x402Merchant.publicKey(), role: "merchant", protocol: "x402", label: "sample-traffic x402 merchant" },
    { address: acc.mppFeePayer.publicKey(), role: "facilitator", protocol: "mpp", label: "sample-traffic MPP fee payer" },
    { address: acc.mppMerchant.publicKey(), role: "mpp_server", protocol: "mpp", label: "sample-traffic MPP merchant" },
  ];
  for (const e of entries) {
    const res = await fetch(`${api}/registry`, {
      method: "POST",
      headers: { "content-type": "application/json", "x-admin-token": token },
      body: JSON.stringify({ network: "testnet", evidence: "created by traffic/src/index.ts", ...e }),
    });
    if (!res.ok) throw new Error(`registry ${e.label}: ${res.status} ${await res.text()}`);
    log(`registered ${e.label} ${e.address}`);
  }
}

async function main(): Promise<void> {
  const { values } = parseArgs({
    options: {
      x402: { type: "string", default: "3" },
      mpp: { type: "string", default: "2" },
      api: { type: "string", default: process.env.TRACKER_API ?? "http://localhost:8000" },
    },
  });
  const acc = await loadAccounts(log);
  log(`agent ${acc.agent.publicKey()}`);
  await register(values.api!, process.env.ADMIN_TOKEN, acc);

  const x402Hashes = await runX402(acc, Number(values.x402), log);
  const sponsored = await runMpp(acc, Number(values.mpp), "sponsored", log);
  const push = await runMpp(acc, Number(values.mpp), "push", log);
  log(`done: ${x402Hashes.length} x402, ${sponsored} MPP sponsored, ${push} MPP push payments`);
  log(`explorer: https://stellar.expert/explorer/testnet/account/${acc.agent.publicKey()}`);
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
