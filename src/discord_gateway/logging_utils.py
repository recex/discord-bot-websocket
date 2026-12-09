"""Logging com redação automática de segredos."""
from __future__ import annotations

import logging
import re
from typing import TextIO

_SECRETS: set[str] = set()
_MIN_SECRET_LEN = 8
_REDACTED = "[REDACTED]"
# Formato típico de token Discord: <id base64>.<timestamp>.<hmac>
_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{23,28}\.[A-Za-z0-9_-]{6,7}\.[A-Za-z0-9_-]{27,}")


def register_secret(value: str) -> None:
    if len(value) >= _MIN_SECRET_LEN:
        _SECRETS.add(value)


def redact(text: str) -> str:
    for secret in _SECRETS:
        text = text.replace(secret, _REDACTED)
    return _TOKEN_RE.sub(_REDACTED, text)


class RedactingFormatter(logging.Formatter):
    """Redige segredos na mensagem final, inclusive em tracebacks."""

    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


def configure_logging(level: int = logging.INFO, *, stream: TextIO | None = None) -> None:
    """Configura o logging raiz com redação de segredos.

    O logger `websockets` registra frames inteiros em DEBUG (incluindo o
    IDENTIFY com o token); por isso ele é mantido em INFO no mínimo.
    """
    handler = logging.StreamHandler(stream)
    handler.setFormatter(
        RedactingFormatter("%(asctime)s %(levelname)-8s %(name)s: %(message)s")
    )
    handler._discord_gateway = True  # type: ignore[attr-defined]
    root = logging.getLogger()
    for old in [h for h in root.handlers if getattr(h, "_discord_gateway", False)]:
        root.removeHandler(old)
    root.addHandler(handler)
    root.setLevel(level)
    logging.getLogger("websockets").setLevel(max(level, logging.INFO))