// Real x402 payments on testnet: an HTTP merchant answering 402 + a local facilitator that
// verifies and settles (fee-sponsored), paid by an agent using the official @x402 client.
import { x402Client } from "@x402/core/client";
import { x402Facilitator } from "@x402/core/facilitator";
import { type FacilitatorClient, x402ResourceServer } from "@x402/core/server";
import type { PaymentPayload, PaymentRequired, PaymentRequirements } from "@x402/core/types";
import { createEd25519Signer } from "@x402/stellar";
import { ExactStellarScheme as ClientScheme } from "@x402/stellar/exact/client";
import { ExactStellarScheme as FacilitatorScheme } from "@x402/stellar/exact/facilitator";
import { ExactStellarScheme as ServerScheme } from "@x402/stellar/exact/server";
import type { Accounts } from "./accounts.js";
import { serve } from "./http.js";

const NETWORK = "stellar:testnet" as const;
export const XLM_SAC_TESTNET = "CDLZFC3SYJYDZT7K67VZ75HPJVIEUVNIXF47ZG2FB2RMQQVU2HHGCYSC";

const b64 = (o: unknown) => Buffer.from(JSON.stringify(o)).toString("base64");
const unb64 = <T>(s: string) => JSON.parse(Buffer.from(s, "base64").toString("utf8")) as T;

export async function runX402(acc: Accounts, count: number, log: (m: string) => void): Promise<string[]> {
  // Facilitator: in-process, signs + submits as acc.x402Facilitator (fees sponsored).
  const facilitator = new x402Facilitator().register(
    NETWORK,
    new FacilitatorScheme([createEd25519Signer(acc.x402Facilitator.secret(), NETWORK)]),
  );
  const facilitatorClient: FacilitatorClient = {
    verify: (p, r) => facilitator.verify(p, r),
    settle: (p, r) => facilitator.settle(p, r),
    getSupported: async () => facilitator.getSupported() as never,
  };
  const resourceServer = new x402ResourceServer(facilitatorClient).register(NETWORK, new ServerScheme());
  await resourceServer.initialize();

  const price = { asset: XLM_SAC_TESTNET, amount: "1000000" }; // 0.1 XLM in stroops
  const { url, server } = await serve(async (req) => {
    const resource = { url: req.url, description: "sample paid API", mimeType: "application/json" };
    const [requirements] = await resourceServer.buildPaymentRequirements({
      scheme: "exact",
      payTo: acc.x402Merchant.publicKey(),
      price,
      network: NETWORK,
      maxTimeoutSeconds: 300,
    });
    const header = req.headers.get("payment-signature");
    if (!header) {
      const body: PaymentRequired = { x402Version: 2, error: "Payment required", resource, accepts: [requirements] };
      return new Response(JSON.stringify({ error: "Payment required" }), {
        status: 402,
        headers: { "payment-required": b64(body), "content-type": "application/json" },
      });
    }
    const payload = unb64<PaymentPayload>(header);
    const reqs = payload.accepted as PaymentRequirements;
    const verified = await resourceServer.verifyPayment(payload, reqs);
    if (!verified.isValid) return new Response(JSON.stringify(verified), { status: 402 });
    const settled = await resourceServer.settlePayment(payload, reqs);
    if (!settled.success) return new Response(JSON.stringify(settled), { status: 402 });
    return new Response(JSON.stringify({ data: "paid content", tx: settled.transaction }), {
      status: 200,
      headers: { "payment-response": b64(settled), "content-type": "application/json" },
    });
  });

  // Spend controls stay on: only our sample asset is allowed, capped at the sample price.
  const client = x402Client.fromConfig({
    schemes: [{ network: "stellar:*", client: new ClientScheme(createEd25519Signer(acc.agent.secret(), NETWORK)) }],
    spendControls: { allowedAssets: [{ network: NETWORK, asset: XLM_SAC_TESTNET, maxAmountPerPayment: price.amount }] },
  });
  const hashes: string[] = [];
  try {
    for (let i = 0; i < count; i++) {
      const first = await fetch(`${url}/paid`);
      if (first.status !== 402) throw new Error(`expected 402, got ${first.status}`);
      const required = unb64<PaymentRequired>(first.headers.get("payment-required")!);
      const payload = await client.createPaymentPayload(required);
      const paid = await fetch(`${url}/paid`, { headers: { "payment-signature": b64(payload) } });
      const body = (await paid.json()) as { tx?: string };
      if (paid.status !== 200 || !body.tx) throw new Error(`x402 payment failed: ${JSON.stringify(body)}`);
      hashes.push(body.tx);
      log(`x402 #${i + 1}: 0.1 XLM agent → merchant, settled by facilitator, tx ${body.tx}`);
    }
  } finally {
    server.close();
  }
  return hashes;
}
