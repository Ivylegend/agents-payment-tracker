// Real MPP `charge` payments on testnet with the official @stellar/mpp SDK.
// - sponsored pull: server's feePayer submits (on-chain identical in shape to x402)
// - push: the agent submits its own transfer, server verifies the hash
import { Mppx as ClientMppx, stellar as clientStellar } from "@stellar/mpp/charge/client";
import { Mppx as ServerMppx, Store, stellar as serverStellar } from "@stellar/mpp/charge/server";
import type { Accounts } from "./accounts.js";
import { serve } from "./http.js";
import { XLM_SAC_TESTNET } from "./x402.js";

type Mode = "sponsored" | "push";

/** MPP receipts are base64url JSON; for Stellar `reference` is the settlement tx hash. */
function receiptTxHash(header: string | null): string | undefined {
  if (!header) return undefined;
  try {
    const r = JSON.parse(Buffer.from(header, "base64url").toString("utf8")) as { reference?: unknown };
    return typeof r.reference === "string" && /^[0-9a-f]{64}$/i.test(r.reference) ? r.reference : undefined;
  } catch {
    return undefined;
  }
}

/** Returns the tx hashes of the payments made. */
export async function runMpp(acc: Accounts, count: number, mode: Mode, log: (m: string) => void): Promise<string[]> {
  const server = ServerMppx.create({
    secretKey: Buffer.from(acc.mppMerchant.rawSecretKey()).toString("hex"),
    realm: "agent-payments-tracker-sample",
    methods: [
      serverStellar.charge({
        recipient: acc.mppMerchant.publicKey(),
        currency: XLM_SAC_TESTNET,
        network: "stellar:testnet",
        store: Store.memory(),
        ...(mode === "sponsored" ? { feePayer: { envelopeSigner: acc.mppFeePayer } } : {}),
      }),
    ],
  });
  const { url, server: http } = await serve(async (req) => {
    const result = await server.charge({ amount: "0.05", description: "sample MPP call" })(req);
    if (result.status === 402) return result.challenge;
    return result.withReceipt(Response.json({ data: "paid content" }));
  });

  const client = ClientMppx.create({
    polyfill: false,
    methods: [clientStellar.charge({ keypair: acc.agent, mode: mode === "push" ? "push" : "pull" })],
  });
  const hashes: string[] = [];
  try {
    for (let i = 0; i < count; i++) {
      const res = await client.fetch(`${url}/paid`);
      const receipt = res.headers.get("payment-receipt");
      if (res.status !== 200) throw new Error(`MPP ${mode} failed: ${res.status} ${await res.text()}`);
      const hash = receiptTxHash(receipt);
      if (hash) hashes.push(hash);
      log(`mpp ${mode} #${i + 1}: 0.05 XLM agent → mpp merchant, tx ${hash ?? "(no receipt hash)"}`);
    }
  } finally {
    http.close();
  }
  return hashes;
}
