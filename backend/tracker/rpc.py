"""Minimal Stellar RPC JSON-RPC client with retry and exponential backoff."""

from __future__ import annotations

import logging
import random
import time
from typing import Any, Protocol

import httpx

log = logging.getLogger(__name__)

# JSON-RPC error codes that mean "your request is wrong", which retrying will not fix.
_NON_RETRYABLE = {-32600, -32601, -32602}


class RpcError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(f"RPC error {code}: {message}")
        self.code = code
        self.message = message


class RpcTransport(Protocol):
    def call(self, method: str, params: dict[str, Any] | None = None) -> Any: ...


class StellarRpc:
    """Typed helpers over a transport. A transport is anything with `call()`; tests inject a fake."""

    def __init__(self, transport: RpcTransport) -> None:
        self.t = transport

    def health(self) -> dict[str, Any]:
        return dict(self.t.call("getHealth"))

    def latest_ledger(self) -> int:
        return int(self.t.call("getLatestLedger")["sequence"])

    def get_transactions(
        self, *, start_ledger: int | None = None, cursor: str | None = None, limit: int = 200
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"pagination": {"limit": limit}}
        if cursor:
            params["pagination"]["cursor"] = cursor
        else:
            params["startLedger"] = start_ledger
        return dict(self.t.call("getTransactions", params))

    def get_transaction(self, tx_hash: str) -> dict[str, Any]:
        return dict(self.t.call("getTransaction", {"hash": tx_hash}))

    def get_ledger_entries(self, keys: list[str]) -> list[dict[str, Any]]:
        res = self.t.call("getLedgerEntries", {"keys": keys})
        return list(res.get("entries") or [])

    def simulate(self, tx_xdr: str) -> dict[str, Any]:
        return dict(self.t.call("simulateTransaction", {"transaction": tx_xdr}))


class HttpTransport:
    def __init__(
        self,
        url: str,
        *,
        max_retries: int = 6,
        timeout: float = 30.0,
        base_delay: float = 0.5,
        max_delay: float = 30.0,
    ) -> None:
        self.url = url
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.client = httpx.Client(timeout=timeout, headers={"User-Agent": "agent-payments-tracker/0.1"})
        self._id = 0

    def call(self, method: str, params: dict[str, Any] | None = None) -> Any:
        attempt = 0
        while True:
            self._id += 1
            try:
                resp = self.client.post(
                    self.url,
                    json={"jsonrpc": "2.0", "id": self._id, "method": method, "params": params or {}},
                )
                if resp.status_code == 429 or resp.status_code >= 500:
                    raise httpx.HTTPStatusError(
                        f"HTTP {resp.status_code}", request=resp.request, response=resp
                    )
                resp.raise_for_status()
                body = resp.json()
                if "error" in body:
                    err = body["error"]
                    raise RpcError(int(err.get("code", 0)), str(err.get("message", "")))
                return body["result"]
            except RpcError as e:
                if e.code in _NON_RETRYABLE or attempt >= self.max_retries:
                    raise
                self._sleep(attempt, method, e)
            except (httpx.TransportError, httpx.HTTPStatusError, ValueError) as e:
                if attempt >= self.max_retries:
                    raise
                self._sleep(attempt, method, e)
            attempt += 1

    def _sleep(self, attempt: int, method: str, err: Exception) -> None:
        delay = min(self.max_delay, self.base_delay * 2**attempt) * (0.5 + random.random() / 2)
        log.warning("rpc %s failed (%s); retry %d in %.1fs", method, err, attempt + 1, delay)
        time.sleep(delay)
