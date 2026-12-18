"""Known accounts, contracts and tokens, with the evidence for each entry.

See docs/PAYMENT_FORMAT.md for how each one was identified. You can add more entries at runtime
with POST /registry; the seed is (re)loaded at startup.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Role = Literal["facilitator", "merchant", "router", "mpp_server"]
Protocol = Literal["x402", "mpp", "unknown"]


@dataclass(frozen=True)
class SeedAccount:
    network: str
    address: str
    role: Role
    protocol: Protocol
    label: str
    evidence: str


SEED_ACCOUNTS: tuple[SeedAccount, ...] = (
    # ---- x402 facilitators observed settling payments to the official x402 demo payTo
    SeedAccount(
        "testnet",
        "GA6THKUY2XJZOBRFMEQMMEADSCQLCZ2QMQWAWMMDXBTE7SARKAXVH7TL",
        "facilitator",
        "x402",
        "x402 facilitator (fee-bump, OZ channels)",
        "fee source of x402 demo tx 4b3e28b8…10c4",
    ),
    SeedAccount(
        "testnet",
        "GABLUEASIRH3TUP3P4RXEZ3FYYMQDYOA7BYIFXD2S7ZQ5QMRE26AQ7ND",
        "facilitator",
        "x402",
        "x402 facilitator",
        "source of x402 demo tx ec7583d2…be90a",
    ),
    SeedAccount(
        "testnet",
        "GCFLEWSNZ3TAGY55GVBSTSAZMWCTAALP2RJCZ4KKFX2F4H3JZRCYVRVP",
        "facilitator",
        "x402",
        "x402 facilitator (fee-bump)",
        "fee source of x402 demo tx 69dc9f46…24ee",
    ),
    SeedAccount(
        "mainnet",
        "GA5SXMFJTUPTZRIEKM6XZLCYOZRMUEE6KGAHL3GXDBG64DYOUIWYIF3M",
        "facilitator",
        "x402",
        "x402 facilitator (fee-bump, OZ channels)",
        "fee source of mainnet x402 demo tx 69b3856f…43c5a",
    ),
    # ---- merchants (payTo) from live 402 challenges
    SeedAccount(
        "testnet",
        "GCHEI4PQEFJOA27MNZRPQNLGURS6KASW76X5UZCUZIXCOJLKXYCXOR2W",
        "merchant",
        "x402",
        "stellar.org x402 demo",
        "payTo in 402 challenge of stellar.org/x402-demo/api/protected/testnet",
    ),
    SeedAccount(
        "mainnet",
        "GCGUB2W3C53ACYA5GQD5JDLVGRUNYXHWXU3K4OCEWM6B6OGEDGFY5SAR",
        "merchant",
        "x402",
        "stellar.org x402 demo",
        "payTo in 402 challenge of stellar.org/x402-demo/api/protected/mainnet",
    ),
    SeedAccount(
        "testnet",
        "GCI2R2NNC36LLEEEPNSWMDSSE4KFZDFJKXNNKH5V6Y6452G7IUMNW2Z4",
        "mpp_server",
        "mpp",
        "MPP chat demo (mpp.stellar.buzz)",
        "recipient in channel challenge of mpp-server.stellar.buzz",
    ),
    # ---- mixed router: accepts both x402 and MPP, so the protocol cannot be split
    SeedAccount(
        "mainnet",
        "GB5LCXFTBHXJ32XQBHX4EQKQPCHZRHU3XXHHN54QE3O3QTAN6RQZ3XEE",
        "router",
        "unknown",
        "MPP Router gas sponsor (x402+MPP)",
        "apiserver.mpprouter.dev/health stellar.gas_sponsor",
    ),
    SeedAccount(
        "mainnet",
        "GDK3AVW3YE6UL3J4WLNKBMP65KSY32YPUKIOC6PXW65XJ3LEG3YIDXXB",
        "router",
        "unknown",
        "MPP Router pool (x402+MPP)",
        "apiserver.mpprouter.dev/health stellar.router_pool",
    ),
)

# One-way payment channel contract wasm (stellar-experimental/one-way-channel), read from the
# contract instances of channels created by the MPP demo factory CDT3EF73…NJ44 on testnet.
MPP_CHANNEL_WASM_HASHES: frozenset[str] = frozenset(
    {
        "605c9ea164a36fe771fdbdf38cd99f20ca8c25cbaa6de8ac43bcff72f7397bcf",
    }
)

# token contract → (code, decimals). Anything else is resolved through symbol()/decimals() simulation.
KNOWN_TOKENS: dict[str, dict[str, tuple[str, int]]] = {
    "testnet": {
        "CBIELTK6YBZJU5UP2WWQEUCYKLPU6AUNZ2BQ4WWFEIE3USCIHMXQDAMA": ("USDC", 7),
        "CDLZFC3SYJYDZT7K67VZ75HPJVIEUVNIXF47ZG2FB2RMQQVU2HHGCYSC": ("XLM", 7),
    },
    "mainnet": {
        "CCW67TSZV3SSS2HXMBQ5JFGCKJNXKZM7UQUWUZPUTHXSTZLEO7SJMI75": ("USDC", 7),
        "CAS3J7GYLGXMF6TDJBBYYSE3HQ6BBSMLNUQ34T6TZMYMW2EVH34XOWMA": ("XLM", 7),
        "CDTKPWPLOURQA2SGTKTUQOWRCBZEORB4BWBOMJ3D3ZTQQSGE5F6JBQLV": ("EURC", 7),
    },
}

# Assets counted in "USD volume" (1:1 USD stablecoins).
USD_STABLES: frozenset[str] = frozenset({"USDC", "USDT", "USDT0", "PYUSD", "USDGLO"})
