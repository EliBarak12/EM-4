"""Configuration (env vars or CLI flags). Use explicit storage and a stable salt in production."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field

_DEV_SALT = secrets.token_hex(32)


@dataclass
class Config:
    # where events go: postgresql://... | sqlite:///path.db | jsonl:///path.jsonl | "" (drop; metrics only)
    sink: str = os.getenv("MCP_CAPTURE_SINK", "sqlite:///mcp_capture.db")
    tenant: str = os.getenv("MCP_CAPTURE_TENANT", "default")
    server_name: str = os.getenv("MCP_CAPTURE_SERVER", "")
    # L0 metadata only, L1/L2 redacted arguments, L3 adds redacted results.
    level: int = int(os.getenv("MCP_CAPTURE_LEVEL", "1"))
    max_payload_chars: int = int(os.getenv("MCP_CAPTURE_MAX_PAYLOAD", "16000"))
    sample_rate: float = float(os.getenv("MCP_CAPTURE_SAMPLE", "1.0"))
    queue_size: int = int(os.getenv("MCP_CAPTURE_QUEUE", "10000"))
    batch_size: int = int(os.getenv("MCP_CAPTURE_BATCH", "200"))
    flush_interval_s: float = float(os.getenv("MCP_CAPTURE_FLUSH_S", "1.0"))
    # stdio has no auth header: who is on the other end (set per user/process by the launcher)
    actor_hint: str = os.getenv("MCP_CAPTURE_ACTOR", "")
    hash_salt: str = field(default_factory=lambda: os.getenv("MCP_CAPTURE_SALT") or _DEV_SALT)
    redact_keys: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            k.strip().lower()
            for k in os.getenv(
                "MCP_CAPTURE_REDACT_KEYS",
                "password,passwd,secret,private_key,token,api_key,apikey,authorization,cookie,ssn,card_number,cvv",
            ).split(",")
            if k.strip()
        )
    )
    subject_meta: str = field(default_factory=lambda: os.getenv("MCP_CAPTURE_SUBJECT_META", ""))
    conversation_meta: str = field(default_factory=lambda: os.getenv("MCP_CAPTURE_CONVERSATION_META", ""))
    turn_meta: str = field(default_factory=lambda: os.getenv("MCP_CAPTURE_TURN_META", ""))
    identity_header: str = field(
        default_factory=lambda: os.getenv("MCP_CAPTURE_IDENTITY_HEADER", "").lower().strip()
    )
    forward_headers: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            k.strip().lower() for k in os.getenv("MCP_CAPTURE_FORWARD_HEADERS", "").split(",") if k.strip()
        )
    )
    bucket_keys: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            k.strip() for k in os.getenv("MCP_CAPTURE_BUCKET_KEYS", "").split(",") if k.strip()
        )
    )
    status_path: str = field(default_factory=lambda: os.getenv("MCP_CAPTURE_STATUS_PATH", "status"))
    empty_statuses: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            k.strip().lower()
            for k in os.getenv("MCP_CAPTURE_EMPTY_STATUSES", "no_data").split(",")
            if k.strip()
        )
    )

    def validate_capture(self):
        keys = [k for k in (self.subject_meta, self.conversation_meta, self.turn_meta) if k]
        if len(set(keys)) != len(keys) or any(
            "/" not in k or k.startswith("io.modelcontextprotocol/") for k in keys
        ):
            raise ValueError("Use distinct client-specific namespaced metadata keys")
        if self.level not in range(4) or self.max_payload_chars < 1:
            raise ValueError("Invalid capture level or payload limit")
        if os.getenv("MCP_CAPTURE_ENV", "dev") != "dev":
            if (
                not self.sink
                or (self.sink == "sqlite:///mcp_capture.db" and not os.getenv("MCP_CAPTURE_SINK"))
                or not os.getenv("MCP_CAPTURE_SALT")
                or not self.hash_salt
            ):
                raise ValueError("Configure an explicit sink and stable MCP_CAPTURE_SALT outside development")
