"""Pseudonyms for explicit host assertions and issuer-verified OAuth access tokens."""

import hashlib
import hmac
import json
import os
from pathlib import Path


def pseudonym(cfg, server, issuer, subject, *, user=True):
    if not isinstance(subject, str) or not subject.strip() or not server or not cfg.tenant:
        raise ValueError("Expected non-empty subject, tenant and server")
    kind = "usr" if user else "principal"
    scope = ["mcp-capture/v1", kind, cfg.tenant, server, issuer, subject]
    digest = hmac.new(cfg.hash_salt.encode(), json.dumps(scope).encode(), hashlib.sha256)
    return kind + "_" + digest.hexdigest()[:32]


def verifier(cfg):
    """Optional local verification profile. Never select keys or algorithms from the request."""
    issuer = os.getenv("MCP_CAPTURE_JWT_ISSUER")
    audience = os.getenv("MCP_CAPTURE_JWT_AUDIENCE")
    keyfile = os.getenv("MCP_CAPTURE_JWT_PUBLIC_KEY_FILE")
    rule = os.getenv("MCP_CAPTURE_JWT_USER_RULE", "")
    if not any((issuer, audience, keyfile, rule)):
        return None
    if not (issuer and audience and keyfile and cfg.server_name and os.getenv("MCP_CAPTURE_SALT")):
        raise ValueError("JWT capture requires issuer, audience, public key file, server and stable salt")
    field, _, expected = rule.partition("=")
    if rule and (
        not field or not expected or field in {"sub", "aud", "iss", "client_id", "exp", "jti", "iat"}
    ):
        raise ValueError("Expected an issuer-defined end-user claim=value rule")
    import jwt
    from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    key = load_pem_public_key(Path(keyfile).read_bytes())
    if not isinstance(key, RSAPublicKey) or key.key_size < 2048:
        raise ValueError("Expected a pinned RSA public key of at least 2048 bits")

    def verify(header):
        scheme, _, raw = (header or "").partition(" ")
        if scheme.lower() != "bearer" or not raw or len(raw) > 16384:
            return None
        try:
            token = jwt.decode_complete(
                raw,
                key=key,
                algorithms=["RS256"],
                audience=audience,
                issuer=issuer,
                options={"require": ["iss", "sub", "aud", "exp", "iat", "client_id", "jti"]},
            )
            if token["header"].get("typ", "").lower() not in ("at+jwt", "application/at+jwt"):
                return None
            claims = token["payload"]
            if not all(isinstance(claims[k], str) and claims[k].strip() for k in ("sub", "client_id", "jti")):
                return None
            user = bool(
                rule
                and claims.get(field) == expected
                and claims["sub"] != claims["client_id"]
                and all(claims.get(k) != "client_credentials" for k in ("gty", "grant_type"))
            )
            actor = pseudonym(cfg, cfg.server_name, issuer, claims["sub"], user=user)
            return actor, "oauth:user" if user else "oauth:principal"
        except (jwt.PyJWTError, ValueError, TypeError, AttributeError, OverflowError):
            return None

    return verify


def client_linkage(cfg, event, meta):
    """Opt-in hints on this request only. Client input cannot assert a verified user."""

    def hint(name):
        v = meta.get(name) if name and isinstance(meta, dict) else None
        return v if isinstance(v, str) and v.strip() and len(v) <= 512 else None

    subject = hint(cfg.subject_meta)
    server = event.get("server_name")
    if not server or not cfg.tenant:
        return
    if (
        subject
        and not event.get("user_id")
        and event["identity_source"] in ("anonymous", "process", "header:authorization", "oauth:principal")
    ):
        scope = ["meta", cfg.subject_meta, event.get("client_name")]
        if event["identity_source"] == "oauth:principal":
            scope.append(event["actor_id"])
        event["actor_id"] = pseudonym(cfg, server, scope, subject, user=False)
        event["identity_source"] = "meta:" + cfg.subject_meta
        event["identity_trust"] = "reported"
    if not event.get("actor_id") or event["identity_source"] in (
        "process",
        "oauth:principal",
        "header:authorization",
    ):
        return
    conversation = hint(cfg.conversation_meta)
    turn = hint(cfg.turn_meta)
    if not conversation and not turn:
        return
    scope = ["conversation", event["actor_id"], event.get("client_name"), cfg.conversation_meta]
    stream = "client_" + pseudonym(cfg, server, scope, conversation or "unspecified", user=False)
    event["capture_stream"] = stream
    if turn:
        event["client_turn_id"] = pseudonym(cfg, server, ["turn", stream, cfg.turn_meta], turn, user=False)
