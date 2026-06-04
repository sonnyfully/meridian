"""Kalshi request signing helpers."""

from __future__ import annotations

import base64
import time
from dataclasses import dataclass
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding


@dataclass(frozen=True)
class SignedKalshiHeaders:
    """Structured Kalshi auth headers."""

    access_key: str
    access_signature: str
    access_timestamp: str

    def as_http_headers(self) -> dict[str, str]:
        return {
            "KALSHI-ACCESS-KEY": self.access_key,
            "KALSHI-ACCESS-SIGNATURE": self.access_signature,
            "KALSHI-ACCESS-TIMESTAMP": self.access_timestamp,
        }


class KalshiAuthSigner:
    """Load a Kalshi private key once and sign requests on demand."""

    def __init__(self, *, api_key_id: str, private_key_path: str | Path) -> None:
        self.api_key_id = api_key_id.strip()
        self.private_key_path = Path(private_key_path)
        if not self.api_key_id:
            raise ValueError("Kalshi API key id must be non-empty")
        if not self.private_key_path.exists():
            raise ValueError(f"Kalshi private key path does not exist: {self.private_key_path}")
        with self.private_key_path.open("rb") as handle:
            self._private_key = serialization.load_pem_private_key(
                handle.read(),
                password=None,
            )

    @staticmethod
    def canonical_path(path: str) -> str:
        normalized = path.split("?", 1)[0].strip()
        if not normalized.startswith("/"):
            raise ValueError("Kalshi signing path must start with '/'")
        return normalized

    def create_signature(self, timestamp_ms: str, method: str, path: str) -> str:
        canonical_method = method.strip().upper()
        if not canonical_method:
            raise ValueError("Kalshi signing method must be non-empty")
        message = f"{timestamp_ms}{canonical_method}{self.canonical_path(path)}".encode("utf-8")
        signature = self._private_key.sign(
            message,
            padding.PSS(
                mgf=padding.MGF1(hashes.SHA256()),
                salt_length=padding.PSS.DIGEST_LENGTH,
            ),
            hashes.SHA256(),
        )
        return base64.b64encode(signature).decode("utf-8")

    def create_headers(
        self,
        *,
        method: str,
        path: str,
        timestamp_ms: str | None = None,
    ) -> SignedKalshiHeaders:
        resolved_timestamp = timestamp_ms or str(int(time.time() * 1000))
        return SignedKalshiHeaders(
            access_key=self.api_key_id,
            access_signature=self.create_signature(resolved_timestamp, method, path),
            access_timestamp=resolved_timestamp,
        )
