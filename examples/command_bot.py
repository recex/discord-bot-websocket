"""Bot de comandos: !ping, !help, !info, !echo <texto>, !time.

Requer MESSAGE CONTENT INTENT habilitada no Developer Portal.

    export DISCORD_BOT_TOKEN='...'
    python examples/command_bot.py
"""
import asyncio
import logging
import time
from datetime import datetime, timezone

from discord_gateway import (
    GatewayClient, Intents, RestClient, Token, __version__, configure_logging,
)

PREFIX = "!"
MAX_REPLY = 2000
STARTED = time.monotonic()

HELP = (
    "**Comandos**\n"
    "`!ping` latência do gateway\n"
    "`!help` esta ajuda\n"
    "`!info` informações do bot\n"
    "`!echo <texto>` repete o texto\n"
    "`!time` hora atual (UTC)"
)


def fmt_uptime(seconds: float) -> str:
    d, r = divmod(int(seconds), 86400)
    h, r = divmod(r, 3600)
    m, s = divmod(r, 60)
    parts = [f"{v}{u}" for v, u in ((d, "d"), (h, "h"), (m, "m")) if v]
    return " ".join(parts + [f"{s}s"])


def build_reply(content: str, *, latency: float | None, bot_name: str = "bot") -> str | None:
    """Função pura (fácil de testar). Retorna None se não for um comando conhecido."""
    content = content.strip()
    if not content.startswith(PREFIX):
        return None
    name, _, arg = content[len(PREFIX):].partition(" ")
    arg = arg.strip()
    match name.lower():
        case "ping":
            return "pong" if latency is None else f"pong ({latency * 1000:.0f} ms)"
        case "help":
            return HELP
        case "info":
            lat = "n/d" if latency is None else f"{latency * 1000:.0f} ms"
            return (f"{bot_name} • discord-bot-websocket v{__version__} • "
                    f"online há {fmt_uptime(time.monotonic() - STARTED)} • latência {lat}")
        case "echo":
            return arg[:MAX_REPLY] if arg else "Uso: `!echo <texto>`"
        case "time":
            return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        case _:
            return None  # silencioso: não responde a prefixos de outros bots


async def main() -> None:
    configure_logging(logging.INFO)
    token = Token.from_env()
    client = GatewayClient(
        token,
        intents=Intents.GUILD_MESSAGES | Intents.DIRECT_MESSAGES | Intents.MESSAGE_CONTENT,
    )

    async with RestClient(token) as rest:

        @client.on("READY")
        async def on_ready(data: dict) -> None:
            logging.info("Logado como %s", data["user"]["username"])

        @client.on("MESSAGE_CREATE")
        async def on_message(msg: dict) -> None:
            if msg.get("author", {}).get("bot"):
                return  # evita loops entre bots
            reply = build_reply(
                msg.get("content", ""),
                latency=client.latency,
                bot_name=(client.user or {}).get("username", "bot"),
            )
            if reply:
                await rest.send_message(msg["channel_id"], reply, reply_to_message_id=msg["id"])

        try:
            await client.run()
        finally:
            await client.close()


if __name__ == "__main__":
    asyncio.run(main())