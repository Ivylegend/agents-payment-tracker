# How x402 and MPP payments look on Stellar

This document records what an x402 or MPP payment actually looks like on-chain. It is based on the
official docs and on real transactions decoded on 2026-12-18. Every hash below can be checked on
[stellar.expert](https://stellar.expert).

## TL;DR

| Payment type | Settles as | Can we tell it apart on-chain? | How the tracker labels it |
|---|---|---|---|
| **x402 (`exact` scheme)** | One `invokeHostFunction` → SEP-41 `transfer(from, to, amount)`. The payer signs only a Soroban **auth entry**. A **facilitator** is the tx source (often inside a fee-bump) | **Not by itself.** Nothing on-chain says "x402": no memo, no special event. The shape (sponsored transfer authorized by an address credential) is distinctive, but other relayers produce it too | `x402` when the submitting account (fee source or tx source) is a **known x402 facilitator** in the registry. Otherwise `unknown` with kind `sponsored_transfer` |
| **MPP `charge`** | The same SEP-41 `transfer`. In *pull+sponsored* mode the server's `feePayer` submits it, exactly like x402. In *push* or unsponsored pull mode the **payer submits it**, which looks like any wallet transfer | **No.** It matches x402 (sponsored) or a plain transfer (unsponsored) | `mpp` only when the submitter or payee is a **known MPP account** in the registry. Otherwise not distinguishable |
| **MPP `channel` (session)** | A one-way-channel contract, opened through a factory `open(...)`, funded with the deposit, then `close(amount, sig)` pays the recipient and refunds the rest | **Yes, structurally.** The channel contract runs a known wasm (`605c9ea1…`) and `close` emits SEP-41 transfer events from the channel | `mpp`, kind `channel_close`, with no registry needed. The amount is what the channel paid the recipient |

**Bottom line:** the tracker shows x402 and MPP charge numbers only for traffic that a known
facilitator, router or merchant settled. Sponsored transfers it cannot attribute are indexed as
`unknown` and kept visible, never relabeled. MPP channel settlements are detected without any
registry.

## Sources read

- Stellar x402 docs: <https://developers.stellar.org/docs/build/agentic-payments/x402> and *Built on Stellar*
- `@x402/stellar` README (client signs auth entries only, facilitator rebuilds and submits, `areFeesSponsored: true`)
- OpenZeppelin Relayer x402 facilitator guide (facilitator checks it is an `invokeHostFunction` calling `transfer`; the envelope is unsigned by the client; fee-bump plus channel accounts for throughput)
- Stellar MPP docs, charge guide and channel guide: <https://developers.stellar.org/docs/build/agentic-payments/mpp>
- `@stellar/mpp` 0.7.1 README (charge pull/push, `feePayer.envelopeSigner` / `feeBumpSigner`; channel `close`, `top_up`, refund)
- Live 402 challenges fetched from public demos: `https://stellar.org/x402-demo/api/protected/{testnet,mainnet}` and `https://mpp-server.stellar.buzz/chat`
- MPP Router public API: `https://apiserver.mpprouter.dev/health` and `/x402/supported`

## 1. x402 on Stellar

### Envelope shape (observed)

```
TransactionEnvelope            usually ENVELOPE_TYPE_TX_FEE_BUMP (OpenZeppelin facilitator), sometimes a plain v1 tx
  fee_source                   facilitator "fund" account       e.g. GA6THKUY… (testnet), GA5SXMFJ… (mainnet)
  inner tx
    source_account             facilitator channel account (rotates per tx: 17 distinct ones in 40 testnet txs)
    memo                       MEMO_NONE (never used)
    operations[0]              INVOKE_HOST_FUNCTION (exactly 1 op)
      invoke_contract
        contract               SEP-41 token (USDC SAC, or any SEP-41 token, e.g. native XLM SAC)
        function               "transfer"
        args                   [from: payer G…, to: payTo G…/C…, amount: i128]
      auth[0]
        credentials            SOROBAN_CREDENTIALS_ADDRESS or SOROBAN_CREDENTIALS_ADDRESS_V2 (both seen!)
          address              == from (the payer)
          signature_expiration ≈ ledger + 53…58  (≈ maxTimeoutSeconds 300 s / 5 s per ledger)
        root_invocation        token.transfer(from, to, amount)
events                         SEP-41 `transfer` event [ "transfer", from, to, (sym) ] value=i128 or {amount,to_muxed_id}
```

### Detection rules used by the classifier

1. Exactly one operation, `INVOKE_HOST_FUNCTION`, calling `transfer` on a contract.
2. An auth entry with `ADDRESS` or `ADDRESS_V2` credentials whose address equals `from`.
3. `from` ≠ inner transaction source, so someone other than the payer submitted it.
4. → candidate *sponsored transfer*. The protocol comes from the **registry**
   ([`backend/tracker/registry_seed.py`](../backend/tracker/registry_seed.py)) by checking the fee
   source, then the inner source, then the payee.

### Known x402 facilitator accounts (evidence: they settle payments to the official demo `payTo`)

The official demo returns these 402 challenges (decoded `payment-required` header):

- testnet: `payTo GCHEI4PQEFJOA27MNZRPQNLGURS6KASW76X5UZCUZIXCOJLKXYCXOR2W`, `asset CBIELTK6…DAMA` (USDC), `amount 100000` (0.01 USDC), `maxTimeoutSeconds 300`, `areFeesSponsored: true`
- mainnet: `payTo GCGUB2W3C53ACYA5GQD5JDLVGRUNYXHWXU3K4OCEWM6B6OGEDGFY5SAR`, `asset CCW67TSZ…MI75` (USDC), `amount 100000`

| Network | Account | Role | Seen in |
|---|---|---|---|
| testnet | `GA6THKUY2XJZOBRFMEQMMEADSCQLCZ2QMQWAWMMDXBTE7SARKAXVH7TL` | fee-bump fund account (OpenZeppelin channels shape) | 15 of the last 40 demo payments |
| testnet | `GABLUEASIRH3TUP3P4RXEZ3FYYMQDYOA7BYIFXD2S7ZQ5QMRE26AQ7ND` | plain-tx facilitator | 23 of the last 40 demo payments |
| testnet | `GCFLEWSNZ3TAGY55GVBSTSAZMWCTAALP2RJCZ4KKFX2F4H3JZRCYVRVP` | fee-bump fund account | 2 of the last 40 demo payments |
| mainnet | `GA5SXMFJTUPTZRIEKM6XZLCYOZRMUEE6KGAHL3GXDBG64DYOUIWYIF3M` | fee-bump fund account | all 36 of the last mainnet demo payments |

### Example transactions (x402)

| Network | Hash | Notes |
|---|---|---|
| testnet | `4b3e28b880452b10ec5336d87367999b68a2006763b0639c821ded7ed55d10c4` | fee-bump by GA6THKUY…, `ADDRESS` creds, 0.01 USDC → demo payTo |
| testnet | `372ccb8417f87df38d8ae29a92abe1f83043618fcd79976877620b5290e60c53` | same facilitator, **`ADDRESS_V2`** creds |
| testnet | `ec7583d28c65705b60e4f43c70dcaa20ae9eb9d421e4c230aa220e08f1cbe90a` | plain tx, source GABLUEAS… |
| mainnet | `69b3856f03475661ee9c2de12fb089fb2f3a1d96eed374aedf4b562f04843c5a` | fee-bump by GA5SXMFJ…, 0.01 USDC → mainnet demo payTo |

## 2. MPP charge

From `@stellar/mpp` 0.7.1 and the charge guide:

- **pull, unsponsored (default):** the client builds and signs the whole tx and the server broadcasts it. The client is the source and pays fees. On-chain this is a **plain self-submitted transfer**.
- **pull, sponsored (`feePayer`):** the client signs only auth entries. The server's `envelopeSigner` is the source, optionally inside a fee-bump. On-chain this is **identical to x402**.
- **push:** the client broadcasts and then sends `signedHash` (`"{challengeId}:{hash}"`, signed off-chain). On-chain this is a **plain self-submitted transfer**.
- No memo and no extra on-chain data. The challenge ID binding happens off-chain.

So an MPP charge can only be attributed through a registry of MPP servers (`feePayer` accounts or
recipients). **Mixed routers:** the MPP Router (`https://apiserver.mpprouter.dev`) accepts both x402
and MPP into one pool. Its health endpoint publishes `router_pool GDK3AVW3…DXXB` and
`gas_sponsor GB5LCXFTBHXJ32XQBHX4EQKQPCHZRHU3XXHHN54QE3O3QTAN6RQZ3XEE` (mainnet). Its own public
settlement ledger reports `"protocol": "unknown"` for every entry. We register it as role
`router`, protocol `unknown`: the payments are counted as agent payments but not split by protocol.

Example (mainnet, router gas sponsor): `ac8efbd4d541c4d424c0298ec070264751d24f96f9b7181a5218b6c2984490bb`
(0.002 USDC, payer `GATR4HD5…`, `ADDRESS` creds, expiration = ledger + 56).

## 3. MPP channel (session)

The official MPP chat demo (`https://mpp.stellar.buzz`) returns this challenge:

```
WWW-Authenticate: Payment method="stellar", intent="channel", request=base64({
  "channelFactory":"CDT3EF73C25AIENBQMIH2PCMQWEXT4YE73ED5SJIARWF4QROL7N6NJ44",
  "deposit":"10000000", "recipient":"GCI2R2NNC36LLEEEPNSWMDSSE4KFZDFJKXNNKH5V6Y6452G7IUMNW2Z4",
  "refundWaitingPeriod":24, "token":"CDLZFC3SYJYDZT7K67VZ75HPJVIEUVNIXF47ZG2FB2RMQQVU2HHGCYSC"})
```

On-chain lifecycle (decoded):

1. **open:** the funder calls the factory `open(salt: bytes32, token, funder, commitment_key: bytes32, recipient, deposit: i128, refund_waiting_period: u32)`. This deploys a channel contract and transfers `deposit` from the funder into it.
   Example: `e7cbfa0fe594438fa63dcaf1ce288c005fba79eb6b78718291b582215ea7a42d` (testnet, 1 XLM deposit)
2. Commitments are signed off-chain. There is **no transaction per request**.
3. **close:** the recipient/server calls `channel.close(amount: i128, signature: bytes64)`. The channel emits a SEP-41 transfer of `amount` to the recipient and refunds the rest to the funder.
   Example: `85aa1dfb3f6f47ae0143fa8784bd90d9075edb7e48f0f4103a7caf0dfddbd210` (testnet: 0.05 XLM to recipient, 0.95 XLM refunded to the funder `GD6MIUZU…`)
4. Other entrypoints named in the docs: `top_up`, `close_start` / refund after the waiting period, and `prepare_commitment` (read-only).

Contract fingerprints (testnet, read through `getLedgerEntries` on the contract instance):

- channel contract wasm: `605c9ea164a36fe771fdbdf38cd99f20ca8c25cbaa6de8ac43bcff72f7397bcf`
- factory wasm: `cfa27b13981a85bb5174920325cf2b0195ee544c93aa67a4d55d3d7c8089575b` (factory `CDT3EF73…NJ44`)

**Detection rule:** a tx that invokes `close` on a contract whose wasm hash is a known one-way-channel
wasm. The payment is the transfer event *from the channel* to the recipient: payee = recipient,
payer = funder (the refund destination, or `open`'s `funder` argument). The amount is the settled
session total, not a per-request amount.

## 4. Assets

| Network | Asset | SEP-41 contract |
|---|---|---|
| testnet | USDC (`GBBD47IF…FLA5`) | `CBIELTK6YBZJU5UP2WWQEUCYKLPU6AUNZ2BQ4WWFEIE3USCIHMXQDAMA` |
| testnet | XLM (native SAC) | `CDLZFC3SYJYDZT7K67VZ75HPJVIEUVNIXF47ZG2FB2RMQQVU2HHGCYSC` |
| mainnet | USDC (`GA5ZSEJY…KZVN`) | `CCW67TSZV3SSS2HXMBQ5JFGCKJNXKZM7UQUWUZPUTHXSTZLEO7SJMI75` |
| mainnet | XLM (native SAC) | `CAS3J7GYLGXMF6TDJBBYYSE3HQ6BBSMLNUQ34T6TZMYMW2EVH34XOWMA` |

Other tokens (EURC, USDT0, …) are stored by contract ID. The tracker resolves a symbol by
simulating the token's `symbol()` call once and caching the result. The amount is stored as a raw
i128 plus `decimals` (7 for SACs).

## 5. Known limits (stated, not hidden)

- **Retention:** public Stellar RPC keeps about 7 days (`ledgerRetentionWindow: 120960`). Backfill earlier than that needs your own RPC with longer retention or a Galexie/data-lake source. The ingester refuses start ledgers older than `oldestLedger` and tells you so.
- **Attribution is only as good as the registry.** A new facilitator shows up as `unknown / sponsored_transfer` until someone adds it to the registry. This is visible on the dashboard as "unattributed sponsored transfers".
- **MPP charge in push mode cannot be detected** unless the payee is a registered MPP merchant.
- **OpenZeppelin Channels is a general relayer.** A non-x402 app that sends a single sponsored `transfer` through the same fund account would be counted as x402. We accept this because the facilitator was observed settling real x402 demo traffic, and we document it here.
