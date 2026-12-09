"""Envia uma mensagem via REST (sem Gateway).

    export DISCORD_BOT_TOKEN='...'
    python examples/send_message.py CHANNEL_ID "texto"
"""
import asyncio
import sys

from discord_gateway import DiscordHTTPError, RestClient, Token


async def main(channel_id: str, text: str) -> int:
    async with RestClient(Token.from_env()) as rest:
        try:
            msg = await rest.send_message(channel_id, text)
        except DiscordHTTPError as exc:
            print(f"Erro: {exc}", file=sys.stderr)
            return 1
    print(f"Enviada: id={msg['id']}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(asyncio.run(main(sys.argv[1], sys.argv[2])))