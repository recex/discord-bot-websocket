"""Cliente REST mínimo (envio de mensagens) com tratamento de rate limit."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from .constants import REPO_URL, REST_BASE_URL, __version__
from .errors import DiscordHTTPError
from .token import Token

log = logging.getLogger("discord_gateway.rest")

MAX_CONTENT_LENGTH = 2000


def _snowflake(value: int | str, name: str) -> str:
    text = str(value)
    if not (text.isascii() and text.isdigit()):
        raise ValueError(f"{name} deve conter apenas dígitos")
    return text


def _retry_after(resp: httpx.Response) -> float:
    try:
        return max(0.0, float(resp.json()["retry_after"]))
    except (ValueError, KeyError, TypeError):
        pass
    try:
        return max(0.0, float(resp.headers["Retry-After"]))
    except (KeyError, ValueError):
        return 1.0


def _to_error(resp: httpx.Response) -> DiscordHTTPError:
    code: int | None = None
    message = resp.reason_phrase
    try:
        body = resp.json()
        if isinstance(body, dict):
            code = body.get("code")
            message = body.get("message", message)
    except ValueError:
        pass
    return DiscordHTTPError(resp.status_code, code, str(message))


class RestClient:
    """Retry apenas em HTTP 429 (a requisição não foi processada, então
    repetir é seguro). Falhas de rede e 5xx NÃO são repetidas: um POST
    repetido poderia duplicar a mensagem."""

    def __init__(
        self,
        token: Token | str,
        *,
        base_url: str = REST_BASE_URL,
        timeout: float = 10.0,
        max_retries: int = 3,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        token = token if isinstance(token, Token) else Token(token)
        self._max_retries = max_retries
        self._sleep = sleep
        self._client = httpx.AsyncClient(
            base_url=base_url,
            timeout=timeout,
            transport=transport,
            headers={
                "Authorization": f"Bot {token.reveal()}",
                "User-Agent": f"DiscordBot ({REPO_URL}, {__version__})",
            },
        )

    async def __aenter__(self) -> "RestClient":
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def request(self, method: str, path: str, *, json: Any = None) -> Any:
        for attempt in range(self._max_retries + 1):
            last = attempt == self._max_retries
            try:
                resp = await self._client.request(method, path.lstrip("/"), json=json)
            except httpx.TransportError as exc:
                raise DiscordHTTPError(
                    None, None, f"erro de rede: {type(exc).__name__}"
                ) from exc
            if resp.status_code == 429 and not last:
                delay = _retry_after(resp)
                log.warning("Rate limit (429); aguardando %.2fs", delay)
                await self._sleep(delay)
                continue
            if resp.is_success:
                return resp.json() if resp.content else None
            raise _to_error(resp)
        raise AssertionError("inalcançável")

    async def send_message(
        self,
        channel_id: int | str,
        content: str,
        *,
        reply_to_message_id: int | str | None = None,
        allowed_mentions: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """POST /channels/{id}/messages.

        Por segurança, `allowed_mentions` padrão é {"parse": []}: nenhuma
        menção (@everyone, @here, usuários, cargos) é disparada.
        """
        channel = _snowflake(channel_id, "channel_id")
        if not content or len(content) > MAX_CONTENT_LENGTH:
            raise ValueError(f"content deve ter entre 1 e {MAX_CONTENT_LENGTH} caracteres")
        body: dict[str, Any] = {
            "content": content,
            "allowed_mentions": allowed_mentions
            if allowed_mentions is not None
            else {"parse": []},
        }
        if reply_to_message_id is not None:
            body["message_reference"] = {
                "message_id": _snowflake(reply_to_message_id, "reply_to_message_id"),
                "fail_if_not_exists": False,
            }
        return await self.request("POST", f"channels/{channel}/messages", json=body)