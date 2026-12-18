"""In-memory registry used by the classifier: known accounts plus a cached wasm resolver."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from tracker.classifier import PaymentProtocol, RegistryHit
from tracker.registry_seed import MPP_CHANNEL_WASM_HASHES, SEED_ACCOUNTS

WasmResolver = Callable[[str], str | None]


class MemoryRegistry:
    def __init__(
        self, network: str, wasm_resolver: WasmResolver | None = None, extra: Iterable[RegistryHit] = ()
    ) -> None:
        self.network = network
        self._accounts: dict[str, RegistryHit] = {
            s.address: RegistryHit(s.address, s.role, s.protocol, s.label)
            for s in SEED_ACCOUNTS
            if s.network == network
        }
        for hit in extra:
            self._accounts[hit.address] = hit
        self._wasm_resolver = wasm_resolver
        self._wasm_cache: dict[str, str | None] = {}

    def add(self, address: str, role: str, protocol: PaymentProtocol, label: str) -> None:
        self._accounts[address] = RegistryHit(address, role, protocol, label)

    def lookup(self, address: str) -> RegistryHit | None:
        return self._accounts.get(address)

    def wasm_hash(self, contract_id: str) -> str | None:
        if contract_id not in self._wasm_cache:
            self._wasm_cache[contract_id] = self._wasm_resolver(contract_id) if self._wasm_resolver else None
        return self._wasm_cache[contract_id]

    def is_mpp_channel(self, contract_id: str) -> bool:
        return self.wasm_hash(contract_id) in MPP_CHANNEL_WASM_HASHES
