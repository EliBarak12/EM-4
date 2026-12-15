"""Configuration (env vars or CLI flags). Defaults are the safe production choice."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field


@dataclass
class Config:
    # where events go: postgresql://... | sqlite:///path.db | jsonl:///path.jsonl | "" (drop; metrics only)
    sink: str = os.getenv("MCP_CAPTURE_SINK", "sqlite:///mcp_capture.db")
    tenant: str = os.getenv("MCP_CAPTURE_TENANT", "default")
    server_name: str = os.getenv("MCP_CAPTURE_SERVER", "")
    # L0 metadata only, L1 args redacted, L2 args full, L3 args + results (truncated). Default L1.
    level: int = int(os.getenv("MCP_CAPTURE_LEVEL", "1"))
    max_payload_chars: int = int(os.getenv("MCP_CAPTURE_MAX_PAYLOAD", "16000"))
    sample_rate: float = float(os.getenv("MCP_CAPTURE_SAMPLE", "1.0"))
    queue_size: int = int(os.getenv("MCP_CAPTURE_QUEUE", "10000"))
    batch_size: int = int(os.getenv("MCP_CAPTURE_BATCH", "200"))
    flush_interval_s: float = float(os.getenv("MCP_CAPTURE_FLUSH_S", "1.0"))
    # stdio has no auth header: who is on the other end (set per user/process by the launcher)
    actor_hint: str = os.getenv("MCP_CAPTURE_ACTOR", "")
    hash_salt: str = os.getenv("MCP_CAPTURE_SALT") or secrets.token_hex(32)
    redact_keys: tuple[str, ...] = field(default_factory=lambda: tuple(
        k.strip().lower() for k in os.getenv(
            "MCP_CAPTURE_REDACT_KEYS", "password,passwd,secret,token,api_key,apikey,authorization,cookie,ssn,card_number,cvv"
        ).split(",") if k.strip()))
