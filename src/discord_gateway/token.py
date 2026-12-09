"""Wrapper de token que não vaza em repr/str/logs."""
from __future__ import annotations

import os

from .errors import ConfigurationError
from .logging_utils import register_secret


class Token:
    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        if not isinstance(value, str):
            raise ConfigurationError("O token deve ser uma string")
        value = value.strip()
        if value.lower().startswith("bot "):
            value = value[4:].strip()
        if not value or any(c.isspace() for c in value):
            raise ConfigurationError("Formato de token inválido")
        self._value = value
        register_secret(value)

    @classmethod
    def from_env(cls, var: str = "DISCORD_BOT_TOKEN") -> "Token":
        value = os.environ.get(var)
        if not value:
            raise ConfigurationError(
                f"Variável de ambiente {var} não definida. "
                "Veja .env.example e o README."
            )
        return cls(value)

    def reveal(self) -> str:
        """Retorna o valor bruto. Use só ao montar Identify/Resume/headers."""
        return self._value

    def __repr__(self) -> str:
        return "Token(***)"

    __str__ = __repr__