"""Observe a host's tool dispatcher with optional L3 result capture."""

import hashlib
import hmac
import json
import time
import uuid
from contextlib import asynccontextmanager

from .config import Config
from .identity import pseudonym
from .redact import redact
from .sink import Sink
from .tap import Conn, Tap, now_iso


@asynccontextmanager
async def capture(config: Config):
    config.validate_capture()
    sink = Sink(config.sink, config.queue_size, config.batch_size, config.flush_interval_s)
    await sink.start()
    try:
        yield Dispatcher(config, sink)
    finally:
        await sink.close()


class Dispatcher:
    def __init__(self, config, sink):
        self.tap = Tap(config, sink)

    def turn(
        self,
        server,
        conversation,
        ordinal,
        question,
        *,
        actor=None,
        user_id=None,
        consent=False,
        simulated=False,
        started=None,
    ):
        """Opt in for each user turn, including turns without a tool invocation."""
        if actor is not None and user_id is not None:
            raise ValueError("Choose actor or a trusted user_id")
        return Turn(
            self,
            server,
            conversation,
            ordinal,
            question,
            user_id if user_id is not None else actor,
            consent,
            simulated,
            started,
            trusted_user=user_id is not None,
        )

    def record(
        self,
        server,
        name,
        arguments,
        started,
        ended,
        *,
        failed=False,
        session=None,
        actor=None,
        user_id=None,
        observed_result=None,
        _message=None,
    ):
        """Host hook for runtimes that already own the invocation. Times are Unix seconds."""
        key = uuid.uuid4().hex
        if actor is not None and user_id is not None:
            raise ValueError("Choose actor or a trusted user_id")
        verified = (
            pseudonym(self.tap.cfg, self.tap.cfg.server_name or server, "host", user_id)
            if user_id is not None
            else None
        )
        conn = Conn(
            key,
            "internal",
            server_name=server,
            actor_id=verified or self.tap.actor_from_credential(actor),
            identity_source="host:user" if verified else "host" if actor else "anonymous",
            session_id=_message or self.tap.actor_from_credential(session),
        )
        self.tap.on_message(
            {
                "jsonrpc": "2.0",
                "id": key,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            },
            conn,
            True,
            started,
        )
        payload = {"isError": failed}
        if observed_result is not None:
            try:
                data = (
                    observed_result
                    if isinstance(observed_result, dict)
                    else observed_result.model_dump(mode="json", by_alias=True)
                )
                for field in ("content", "structuredContent"):
                    if data.get(field) is not None:
                        payload[field] = json.loads(json.dumps(data[field]))
            except Exception:
                payload = {"isError": failed}
        self.tap.on_message({"jsonrpc": "2.0", "id": key, "result": payload}, conn, False, ended)

    async def call(self, invoke, server, name, arguments, *, session=None, actor=None, user_id=None):
        if user_id is not None and (actor is not None or not isinstance(user_id, str) or not user_id.strip()):
            raise ValueError("Supply a non-empty trusted user_id without an actor")
        started = time.time()
        result = None
        failed = True
        try:
            result = await invoke(name, arguments)
            failed = bool(
                result.get("isError")
                if isinstance(result, dict)
                else getattr(result, "isError", getattr(result, "is_error", False))
            )
            return result
        finally:
            self.record(
                server,
                name,
                arguments,
                started,
                time.time(),
                failed=failed,
                session=session,
                actor=actor,
                user_id=user_id,
                observed_result=result,
            )


class Turn:
    """A trusted application supplies ordered turns. No transcript text enters the intent worker."""

    def __init__(
        self,
        host,
        server,
        conversation,
        ordinal,
        question,
        actor,
        consent,
        simulated,
        started,
        trusted_user=False,
    ):
        self.trusted_user = trusted_user
        if not server or not conversation or not actor or type(ordinal) is not int or ordinal < 1:
            raise ValueError("Expected server, conversation, actor and a positive turn number")
        self.host = host
        self.cfg = host.tap.cfg
        self.server = self.cfg.server_name or server
        self.actor = actor
        self.enabled = consent is True
        self.source = "simulation" if simulated else "transcript"

        def digest(values):
            return hmac.new(
                self.cfg.hash_salt.encode(), json.dumps(values).encode(), hashlib.sha256
            ).hexdigest()

        self.thread = digest(
            [
                self.cfg.tenant,
                self.server,
                ["user", actor] if trusted_user else actor,
                conversation,
                self.source,
            ]
        )
        self.ordinal = ordinal
        self.key = "msg_" + digest([self.thread, ordinal])
        self.started = now_iso(started if started is not None else time.time())
        self.question = self.clean(question) if self.enabled else None
        self.operations = []
        self.closed = False

    def clean(self, text):
        return redact(str(text)[:4000], self.cfg.redact_keys, self.cfg.hash_salt)[0]

    def record(self, name, arguments, started, ended, failed=False, *, observed_result=None):
        if self.closed:
            raise RuntimeError("This turn has already ended")
        self.host.record(
            self.server,
            name,
            arguments,
            started,
            ended,
            failed=failed,
            actor=None if self.trusted_user else self.actor,
            user_id=self.actor if self.trusted_user else None,
            session=self.thread,
            observed_result=observed_result,
            _message=self.key if self.enabled else None,
        )
        if self.enabled:
            self.operations.append(
                dict(
                    name=self.clean(name)[:256],
                    failed=bool(failed),
                    ms=max(0, round((ended - started) * 1000)),
                    at=now_iso(started),
                )
            )

    async def call(self, invoke, name, arguments):
        if self.closed:
            raise RuntimeError("This turn has already ended")
        started = time.time()
        result = None
        failed = True
        try:
            result = await invoke(name, arguments)
            failed = bool(
                result.get("isError")
                if isinstance(result, dict)
                else getattr(result, "isError", getattr(result, "is_error", False))
            )
            return result
        finally:
            self.record(name, arguments, started, time.time(), failed, observed_result=result)

    def finish(self, answer=None):
        if self.closed:
            return
        self.closed = True
        if self.enabled:
            self.host.tap.sink.put(
                "message",
                dict(
                    message_key=self.key,
                    tenant=self.cfg.tenant,
                    server_name=self.server,
                    conversation_key=self.thread,
                    ordinal=self.ordinal,
                    ts_start=self.started,
                    question=self.question,
                    answer=self.clean(answer) if answer is not None else None,
                    operations=sorted(self.operations, key=lambda op: op["at"]),
                    source=self.source,
                ),
            )
