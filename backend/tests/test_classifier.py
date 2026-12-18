"""Classifier tests on real Stellar transactions (see tests/fixtures, docs/PAYMENT_FORMAT.md)."""

from __future__ import annotations

from tests.conftest import load_fixture
from tracker.classifier import Payment, classify
from tracker.decode import decode_tx
from tracker.registry import MemoryRegistry

CHANNEL_WASM = "605c9ea164a36fe771fdbdf38cd99f20ca8c25cbaa6de8ac43bcff72f7397bcf"


def run(name: str, registry: MemoryRegistry | None = None) -> list[Payment]:
    fx = load_fixture(name)
    reg = registry or MemoryRegistry(fx["network"])
    return classify(decode_tx(fx["record"]), reg)


def test_x402_testnet_feebump_with_address_creds() -> None:
    [p] = run("x402_testnet_feebump_v1")
    assert p.protocol == "x402"
    assert p.kind == "sponsored_transfer"
    assert p.payer == "GAUJOCRCWN75DDR44YDG75Y6XLPELYEW5YUOVGFNNR4JO3I27ZFKTY7G"
    assert p.payee == "GCHEI4PQEFJOA27MNZRPQNLGURS6KASW76X5UZCUZIXCOJLKXYCXOR2W"
    assert p.token_contract == "CBIELTK6YBZJU5UP2WWQEUCYKLPU6AUNZ2BQ4WWFEIE3USCIHMXQDAMA"
    assert p.amount == 100_000  # 0.01 USDC
    assert p.submitter == "GA6THKUY2XJZOBRFMEQMMEADSCQLCZ2QMQWAWMMDXBTE7SARKAXVH7TL"
    assert p.tx_source != p.submitter  # channel account inside the fee bump
    assert "fee source" in p.attribution


def test_x402_with_address_v2_credentials() -> None:
    [p] = run("x402_testnet_feebump_v2creds")
    assert p.protocol == "x402"
    assert p.payer == "GBS2OSQOL4YYHC3PYNOVUHKHUHMYL5ZZXGZIXXNDZJDSPCT5LR3NKI6I"


def test_x402_plain_tx_facilitator_from_horizon_envelope() -> None:
    [p] = run("x402_testnet_plain")
    assert p.protocol == "x402"
    assert p.submitter == p.tx_source == "GABLUEASIRH3TUP3P4RXEZ3FYYMQDYOA7BYIFXD2S7ZQ5QMRE26AQ7ND"


def test_x402_mainnet() -> None:
    [p] = run("x402_mainnet_feebump")
    assert p.protocol == "x402"
    assert p.token_contract == "CCW67TSZV3SSS2HXMBQ5JFGCKJNXKZM7UQUWUZPUTHXSTZLEO7SJMI75"
    assert p.payee == "GCGUB2W3C53ACYA5GQD5JDLVGRUNYXHWXU3K4OCEWM6B6OGEDGFY5SAR"


def test_router_payment_is_counted_but_protocol_unknown() -> None:
    [p] = run("router_mainnet")
    assert p.kind == "sponsored_transfer"
    assert p.protocol == "unknown"
    assert "router" in p.attribution
    assert p.amount == 20_000


def test_unregistered_sponsored_transfer_is_unknown_not_guessed() -> None:
    [p] = run("sponsored_unknown_testnet")
    assert p.protocol == "unknown"
    assert "not in registry" in p.attribution


def test_registry_addition_relabels() -> None:
    fx = load_fixture("sponsored_unknown_testnet")
    reg = MemoryRegistry("testnet")
    tx = decode_tx(fx["record"])
    reg.add(tx.fee_source, "facilitator", "mpp", "test MPP fee payer")
    [p] = classify(tx, reg)
    assert p.protocol == "mpp"


def test_self_submitted_transfer_is_ignored() -> None:
    assert run("self_transfer_testnet") == []


def test_dex_activity_is_ignored() -> None:
    assert run("dex_replace_batch_testnet") == []


def test_mpp_channel_close_needs_channel_wasm() -> None:
    fx = load_fixture("mpp_channel_close_testnet_horizon")
    # Horizon fixture has no events: classifier must not invent a payment from args alone.
    reg = MemoryRegistry("testnet", wasm_resolver=lambda _cid: CHANNEL_WASM)
    assert classify(decode_tx(fx["record"]), reg) == []
    # And without a matching wasm it is never treated as a channel.
    assert classify(decode_tx(fx["record"]), MemoryRegistry("testnet")) == []


def test_decode_extracts_auth_expiration() -> None:
    tx = decode_tx(load_fixture("x402_testnet_feebump_v1")["record"])
    [op] = tx.ops
    [auth] = op.auth
    assert auth.cred_type == "SOROBAN_CREDENTIALS_ADDRESS"
    assert auth.expiration_ledger is not None and 0 < auth.expiration_ledger - tx.ledger < 120
    # Real contract events decoded (SAC transfer).
    assert any(e.topics[0] == "transfer" for e in op.events)
