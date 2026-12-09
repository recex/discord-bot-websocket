import logging

import pytest

from discord_gateway import ConfigurationError, Token
from discord_gateway.logging_utils import RedactingFormatter, redact


def test_token_never_in_repr_or_str():
    t = Token("super-secret-token-123")
    assert "super-secret" not in repr(t)
    assert "super-secret" not in str(t)
    assert t.reveal() == "super-secret-token-123"


def test_token_strips_bot_prefix():
    assert Token("Bot abcdefgh12345").reveal() == "abcdefgh12345"


@pytest.mark.parametrize("bad", ["", "   ", "has space inside"])
def test_token_rejects_invalid(bad):
    with pytest.raises(ConfigurationError):
        Token(bad)


def test_from_env(monkeypatch):
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "env-token-value-1")
    assert Token.from_env().reveal() == "env-token-value-1"
    monkeypatch.delenv("DISCORD_BOT_TOKEN")
    with pytest.raises(ConfigurationError):
        Token.from_env()


def test_formatter_redacts_registered_secret():
    tok = Token("registered-secret-xyz")
    rec = logging.LogRecord(
        "x", logging.INFO, __file__, 1, "token=%s", (tok.reveal(),), None
    )
    out = RedactingFormatter("%(message)s").format(rec)
    assert "registered-secret-xyz" not in out
    assert "[REDACTED]" in out


def test_redacts_discord_shaped_token():
    fake = "A" * 24 + "." + "B" * 6 + "." + "C" * 27  # montado em runtime
    assert fake not in redact(f"leak: {fake}")