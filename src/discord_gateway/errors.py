"""Exceções públicas da biblioteca."""


class DiscordGatewayError(Exception):
    """Exceção base da biblioteca."""


class ConfigurationError(DiscordGatewayError):
    """Configuração ausente ou inválida."""


class GatewayClosedError(DiscordGatewayError):
    """O Gateway fechou com um código que impede a reconexão."""

    def __init__(self, code: int | None, reason: str = "") -> None:
        self.code = code
        self.reason = reason
        super().__init__(f"Gateway fechado (código {code}): {reason}")


class AuthenticationError(GatewayClosedError):
    """O Discord rejeitou o token."""


class IntentsError(GatewayClosedError):
    """Intents inválidas ou não habilitadas no Developer Portal."""


class DiscordHTTPError(DiscordGatewayError):
    """Erro em uma chamada à API REST."""

    def __init__(self, status: int | None, code: int | None, message: str) -> None:
        self.status = status
        self.code = code
        self.message = message
        super().__init__(f"HTTP {status} (código Discord {code}): {message}")