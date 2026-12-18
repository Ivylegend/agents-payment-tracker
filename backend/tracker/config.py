"""Runtime configuration, read from environment variables (see .env.example)."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

Network = Literal["testnet", "mainnet"]

DEFAULT_RPC: dict[str, str] = {
    "testnet": "https://soroban-testnet.stellar.org",
    "mainnet": "https://mainnet.sorobanrpc.com",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://tracker:tracker@localhost:5432/tracker"

    # Ingester (one process per network)
    network: Network = "testnet"
    rpc_url: str | None = None
    # >0: absolute ledger. <=0: relative to the chain head (e.g. -17280 ≈ 1 day back).
    start_ledger: int = -17280
    page_limit: int = 200
    poll_interval_s: float = 5.0
    rpc_max_retries: int = 6
    # Parallel catch-up when far behind the head (1 = sequential only).
    backfill_workers: int = 4
    backfill_chunk: int = 1000

    # API
    api_cors_origins: str = "*"
    admin_token: str | None = None
    # Used by the API for POST /index/tx (the ingester uses RPC_URL).
    testnet_rpc_url: str | None = None
    mainnet_rpc_url: str | None = None

    def resolved_rpc_url(self) -> str:
        return self.rpc_url or DEFAULT_RPC[self.network]

    def rpc_url_for(self, network: Network) -> str:
        per_network = self.testnet_rpc_url if network == "testnet" else self.mainnet_rpc_url
        return per_network or DEFAULT_RPC[network]


@lru_cache
def get_settings() -> Settings:
    return Settings()
