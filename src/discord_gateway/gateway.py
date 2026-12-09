"""Cliente do Discord Gateway v10 (JSON, sem compressão, um único shard)."""
from __future__ import annotations

import asyncio
import inspect
import json
import logging
import random
import sys
import time
from collections.abc import Awaitable, Callable
from typing import Any

from websockets.asyncio.client import connect as _ws_connect
from websockets.exceptions import ConnectionClosed, WebSocketException

from .backoff import ExponentialBackoff
from .constants import (
    FATAL_CLOSE_CODES,
    GATEWAY_QUERY,
    GATEWAY_URL,
    LIB_NAME,
    NON_RESUMABLE_CLOSE_CODES,
    RECONNECT_CLOSE_CODE,
    Opcode,
)
from .errors import AuthenticationError, GatewayClosedError, IntentsError
from .token import Token

log = logging.getLogger("discord_gateway.gateway")

Handler = Callable[[dict[str, Any]], Awaitable[None]]


def _default_connect(url: str):
    # ping_interval=None: o heartbeat do Discord já cumpre esse papel.
    # max_size alto: o READY de bots em muitas guilds pode passar de 1 MiB.
    return _ws_connect(url, ping_interval=None, max_size=2**26, open_timeout=15)


def _close_code(exc: ConnectionClosed) -> int | None:
    if exc.rcvd is not None:
        return exc.rcvd.code
    if exc.sent is not None:
        return exc.sent.code
    return None


def _close_reason(exc: ConnectionClosed) -> str:
    return exc.rcvd.reason if exc.rcvd is not None else ""


def _fatal_error(code: int, reason: str) -> GatewayClosedError:
    description = FATAL_CLOSE_CODES.get(code, reason)
    if code == 4004:
        return AuthenticationError(code, description)
    if code in (4013, 4014):
        return IntentsError(code, description)
    return GatewayClosedError(code, description)


class GatewayClient:
    """Conexão com o Gateway: Identify, Heartbeat/ACK, Resume e reconexão.

    Uso único: após `close()`, crie uma nova instância.

    `connect` é injetável (padrão: websockets) para permitir testes sem rede.
    """

    def __init__(
        self,
        token: Token | str,
        *,
        intents: int,
        presence: dict[str, Any] | None = None,
        gateway_url: str = GATEWAY_URL,
        backoff: ExponentialBackoff | None = None,
        connect: Callable[[str], Any] | None = None,
        invalid_session_delay: tuple[float, float] = (1.0, 5.0),
    ) -> None:
        self._token = token if isinstance(token, Token) else Token(token)
        self._intents = int(intents)
        self._presence = presence
        self._gateway_url = gateway_url
        self._backoff = backoff or ExponentialBackoff()
        self._connect = connect or _default_connect
        self._invalid_session_delay = invalid_session_delay

        self._handlers: dict[str, list[Handler]] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._ws: Any = None
        self._hb_task: asyncio.Task[None] | None = None
        self._ack_received = True
        self._last_heartbeat_sent = 0.0
        self._stop = asyncio.Event()
        self._running = False
        self._closing = False
        # True quando NÓS fechamos a conexão (op 7, ACK ausente, HELLO inválido).
        # O código de close que volta pode ser outro; a sessão deve ser mantida.
        self._reconnect_requested = False

        self._session_id: str | None = None
        self._resume_url: str | None = None
        self._seq: int | None = None

        self.user: dict[str, Any] | None = None
        self.latency: float | None = None  # segundos, do último heartbeat/ACK

    # ------------------------------------------------------------ propriedades
    @property
    def session_id(self) -> str | None:
        return self._session_id

    @property
    def sequence(self) -> int | None:
        return self._seq

    # ---------------------------------------------------------------- eventos
    def on(self, event: str) -> Callable[[Handler], Handler]:
        """Registra um handler `async def f(data: dict)` para um evento de
        dispatch, ex.: "READY", "MESSAGE_CREATE"."""
        name = event.upper()

        def decorator(func: Handler) -> Handler:
            if not inspect.iscoroutinefunction(func):
                raise TypeError("O handler precisa ser uma função async")
            self._handlers.setdefault(name, []).append(func)
            return func

        return decorator

    def _dispatch(self, name: str, data: Any) -> None:
        for handler in self._handlers.get(name, ()):
            # Em task própria: handler lento não bloqueia heartbeat nem recv.
            task = asyncio.create_task(self._run_handler(handler, name, data))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    @staticmethod
    async def _run_handler(handler: Handler, name: str, data: Any) -> None:
        try:
            await handler(data)
        except Exception:
            log.exception("Erro no handler %s do evento %s", handler.__name__, name)

    # ---------------------------------------------------------- ciclo de vida
    async def run(self) -> None:
        """Conecta e mantém a conexão até `close()` ou erro fatal.

        Levanta AuthenticationError / IntentsError / GatewayClosedError em
        close codes que não adianta retentar.
        """
        if self._running:
            raise RuntimeError("run() já está em execução")
        if self._closing:
            raise RuntimeError("Cliente já fechado; crie uma nova instância")
        self._running = True
        try:
            while not self._closing:
                self._reconnect_requested = False
                url = self._next_url()
                try:
                    async with self._connect(url) as ws:
                        self._ws = ws
                        log.info("Conectado ao Gateway")
                        await self._session(ws)
                except ConnectionClosed as exc:
                    self._handle_close(exc)
                except (OSError, TimeoutError, WebSocketException) as exc:
                    log.warning("Falha de conexão: %s: %s", type(exc).__name__, exc)
                finally:
                    self._ws = None

                if self._closing:
                    break
                delay = self._backoff.next_delay()
                log.info(
                    "Reconectando em %.1fs (tentativa %d, %s)",
                    delay,
                    self._backoff.attempt,
                    "resume" if self._can_resume() else "nova sessão",
                )
                await self._sleep_or_stop(delay)
        finally:
            self._running = False
            for task in list(self._tasks):
                task.cancel()
            if self._tasks:
                await asyncio.gather(*self._tasks, return_exceptions=True)

    async def close(self) -> None:
        """Encerra de forma limpa (close 1000: o bot fica offline)."""
        self._closing = True
        self._stop.set()
        ws = self._ws
        if ws is not None:
            await ws.close(code=1000, reason="client shutdown")

    async def _sleep_or_stop(self, delay: float) -> None:
        try:
            await asyncio.wait_for(self._stop.wait(), timeout=delay)
        except TimeoutError:
            pass

    async def _request_reconnect(self, ws: Any, reason: str) -> None:
        """Fecha com 4000 para que o Discord mantenha a sessão resumível."""
        self._reconnect_requested = True
        await ws.close(code=RECONNECT_CLOSE_CODE, reason=reason)

    # ------------------------------------------------------------------ sessão
    def _can_resume(self) -> bool:
        return self._session_id is not None and self._seq is not None

    def _reset_session(self) -> None:
        self._session_id = None
        self._resume_url = None
        self._seq = None

    def _next_url(self) -> str:
        if self._can_resume() and self._resume_url:
            return self._resume_url
        return self._gateway_url

    def _handle_close(self, exc: ConnectionClosed) -> None:
        code = _close_code(exc)
        reason = _close_reason(exc)
        log.warning("Gateway fechou a conexão: código=%s motivo=%r", code, reason)
        if self._closing:
            return
        if code in FATAL_CLOSE_CODES:
            raise _fatal_error(code, reason)
        if self._reconnect_requested:
            return  # fomos nós; mantém a sessão para Resume
        if code in NON_RESUMABLE_CLOSE_CODES:
            self._reset_session()

    async def _session(self, ws: Any) -> None:
        try:
            while True:
                raw = await ws.recv()
                try:
                    payload = json.loads(raw)
                except (TypeError, ValueError):
                    log.warning("Frame não-JSON descartado")
                    continue
                if isinstance(payload, dict):
                    await self._handle_payload(ws, payload)
        finally:
            await self._cancel_heartbeat()

    async def _handle_payload(self, ws: Any, payload: dict[str, Any]) -> None:
        op = payload.get("op")
        if op == Opcode.DISPATCH:
            self._on_dispatch(payload)
        elif op == Opcode.HEARTBEAT:
            # O servidor pediu um heartbeat imediato.
            await self._send_heartbeat(ws)
        elif op == Opcode.HEARTBEAT_ACK:
            if not self._ack_received:
                self._ack_received = True
                self.latency = time.monotonic() - self._last_heartbeat_sent
        elif op == Opcode.HELLO:
            await self._on_hello(ws, payload)
        elif op == Opcode.RECONNECT:
            log.info("Servidor pediu reconexão (op 7)")
            await self._request_reconnect(ws, "reconnect requested")
        elif op == Opcode.INVALID_SESSION:
            await self._on_invalid_session(ws, payload)
        else:
            log.debug("Opcode ignorado: %r", op)

    def _on_dispatch(self, payload: dict[str, Any]) -> None:
        seq = payload.get("s")
        if seq is not None:
            self._seq = seq
        name = payload.get("t")
        data = payload.get("d")
        if name == "READY" and isinstance(data, dict):
            self._session_id = data.get("session_id")
            url = data.get("resume_gateway_url")
            # Só aceita URL wss:// vinda do Discord.
            if isinstance(url, str) and url.startswith("wss://"):
                self._resume_url = url.rstrip("/") + GATEWAY_QUERY
            else:
                self._resume_url = None
            self.user = data.get("user")
            self._backoff.reset()
            log.info("READY: sessão estabelecida")
        elif name == "RESUMED":
            self._backoff.reset()
            log.info("RESUMED: sessão retomada")
        if isinstance(name, str):
            self._dispatch(name, data)

    async def _on_hello(self, ws: Any, payload: dict[str, Any]) -> None:
        data = payload.get("d")
        interval_ms = data.get("heartbeat_interval") if isinstance(data, dict) else None
        if not isinstance(interval_ms, (int, float)) or interval_ms <= 0:
            log.error("HELLO malformado; reconectando")
            await self._request_reconnect(ws, "malformed hello")
            return
        self._ack_received = True
        await self._cancel_heartbeat()
        self._hb_task = asyncio.create_task(
            self._heartbeat_loop(ws, interval_ms / 1000)
        )
        await self._identify_or_resume(ws)

    async def _on_invalid_session(self, ws: Any, payload: dict[str, Any]) -> None:
        resumable = bool(payload.get("d"))
        log.warning("Sessão inválida (resumable=%s)", resumable)
        if not resumable:
            self._reset_session()
        # Doc do Discord: esperar 1-5s aleatórios antes de reenviar.
        await asyncio.sleep(random.uniform(*self._invalid_session_delay))
        await self._identify_or_resume(ws)

    # ------------------------------------------------------------- heartbeat
    async def _heartbeat_loop(self, ws: Any, interval: float) -> None:
        try:
            await asyncio.sleep(interval * random.random())  # jitter inicial
            while True:
                if not self._ack_received:
                    log.warning("Sem Heartbeat ACK; conexão considerada morta")
                    await self._request_reconnect(ws, "heartbeat ACK missing")
                    return
                await self._send_heartbeat(ws)
                await asyncio.sleep(interval)
        except ConnectionClosed:
            return

    async def _send_heartbeat(self, ws: Any) -> None:
        self._ack_received = False
        self._last_heartbeat_sent = time.monotonic()
        await self._send(ws, Opcode.HEARTBEAT, self._seq)

    async def _cancel_heartbeat(self) -> None:
        task, self._hb_task = self._hb_task, None
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    # ------------------------------------------------------ identify / resume
    async def _identify_or_resume(self, ws: Any) -> None:
        if self._can_resume():
            log.info("Enviando Resume (seq=%s)", self._seq)
            await self._send(
                ws,
                Opcode.RESUME,
                {
                    "token": self._token.reveal(),
                    "session_id": self._session_id,
                    "seq": self._seq,
                },
            )
            return
        log.info("Enviando Identify")
        data: dict[str, Any] = {
            "token": self._token.reveal(),
            "intents": self._intents,
            "properties": {"os": sys.platform, "browser": LIB_NAME, "device": LIB_NAME},
        }
        if self._presence:
            data["presence"] = self._presence
        await self._send(ws, Opcode.IDENTIFY, data)

    @staticmethod
    async def _send(ws: Any, op: int, data: Any) -> None:
        # Nunca logar o payload: Identify/Resume contêm o token.
        log.debug("Enviando op=%s", int(op))
        await ws.send(json.dumps({"op": int(op), "d": data}, separators=(",", ":")))