// Testnet accounts for sample traffic. Generated once, funded by Friendbot, kept in
// traffic/.keys.testnet.json (gitignored) so reruns reuse the same merchants/facilitators.
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { Horizon, Keypair } from "@stellar/stellar-sdk";

export const ROLES = ["agent", "x402Merchant", "x402Facilitator", "mppMerchant", "mppFeePayer"] as const;
export type Role = (typeof ROLES)[number];
export type Accounts = Record<Role, Keypair>;

const HORIZON = "https://horizon-testnet.stellar.org";
// TRAFFIC_KEYFILE lets Docker keep the keys on a volume between runs.
const KEYFILE = process.env.TRAFFIC_KEYFILE ?? join(dirname(fileURLToPath(import.meta.url)), "..", ".keys.testnet.json");

async function isFunded(pub: string): Promise<boolean> {
  try {
    await new Horizon.Server(HORIZON).loadAccount(pub);
    return true;
  } catch {
    return false;
  }
}

async function friendbot(pub: string): Promise<void> {
  const res = await fetch(`https://friendbot.stellar.org?addr=${encodeURIComponent(pub)}`);
  if (!res.ok && !(await isFunded(pub))) throw new Error(`friendbot failed for ${pub}: ${res.status}`);
}

export async function loadAccounts(log: (m: string) => void): Promise<Accounts> {
  const stored: Partial<Record<Role, string>> = existsSync(KEYFILE)
    ? JSON.parse(readFileSync(KEYFILE, "utf8"))
    : {};
  const out = {} as Accounts;
  for (const role of ROLES) {
    const kp = stored[role] ? Keypair.fromSecret(stored[role]!) : Keypair.random();
    stored[role] = kp.secret();
    out[role] = kp;
  }
  writeFileSync(KEYFILE, JSON.stringify(stored, null, 1), { mode: 0o600 });
  for (const role of ROLES) {
    const pub = out[role].publicKey();
    if (!(await isFunded(pub))) {
      log(`funding ${role} ${pub} via friendbot`);
      await friendbot(pub);
    }
  }
  return out;
}
