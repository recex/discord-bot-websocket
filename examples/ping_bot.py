"""Responde "!ping" com a latência do heartbeat.

Requer no Developer Portal: Bot > Privileged Gateway Intents >
MESSAGE CONTENT INTENT habilitada (senão o Gateway fecha com 4014).

    export DISCORD_BOT_TOKEN='...'
    python examples/ping_bot.py
"""
import asyncio
import logging

from discord_gateway import GatewayClient, Intents, RestClient, Token, configure_logging


async def main() -> None:
    configure_logging(logging.INFO)
    token = Token.from_env()
    intents = Intents.GUILD_MESSAGES | Intents.DIRECT_MESSAGES | Intents.MESSAGE_CONTENT
    client = GatewayClient(token, intents=intents)

    async with RestClient(token) as rest:

        @client.on("READY")
        async def on_ready(data: dict) -> None:
            logging.info("Logado como %s", data["user"]["username"])

        @client.on("MESSAGE_CREATE")
        async def on_message(msg: dict) -> None:
            if msg.get("author", {}).get("bot"):
                return
            if msg.get("content", "").strip() == "!ping":
                ms = f"{client.latency * 1000:.0f} ms" if client.latency else "n/d"
                await rest.send_message(
                    msg["channel_id"], f"pong ({ms})", reply_to_message_id=msg["id"]
                )

        try:
            await client.run()
        finally:
            await client.close()


if __name__ == "__main__":
    asyncio.run(main())