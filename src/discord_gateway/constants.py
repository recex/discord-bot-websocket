"""Constantes do protocolo Discord Gateway / API v10."""
from enum import IntEnum, IntFlag

__version__ = "0.1.0"
LIB_NAME = "discord-bot-websocket"
REPO_URL = "https://github.com/recex/discord-bot-websocket"

API_VERSION = 10
GATEWAY_QUERY = f"/?v={API_VERSION}&encoding=json"
GATEWAY_URL = f"wss://gateway.discord.gg{GATEWAY_QUERY}"
REST_BASE_URL = f"https://discord.com/api/v{API_VERSION}"


class Opcode(IntEnum):
    DISPATCH = 0
    HEARTBEAT = 1
    IDENTIFY = 2
    RESUME = 6
    RECONNECT = 7
    INVALID_SESSION = 9
    HELLO = 10
    HEARTBEAT_ACK = 11


class Intents(IntFlag):
    GUILDS = 1 << 0
    GUILD_MEMBERS = 1 << 1  # privilegiada
    GUILD_MODERATION = 1 << 2
    GUILD_EXPRESSIONS = 1 << 3
    GUILD_INTEGRATIONS = 1 << 4
    GUILD_WEBHOOKS = 1 << 5
    GUILD_INVITES = 1 << 6
    GUILD_VOICE_STATES = 1 << 7
    GUILD_PRESENCES = 1 << 8  # privilegiada
    GUILD_MESSAGES = 1 << 9
    GUILD_MESSAGE_REACTIONS = 1 << 10
    GUILD_MESSAGE_TYPING = 1 << 11
    DIRECT_MESSAGES = 1 << 12
    DIRECT_MESSAGE_REACTIONS = 1 << 13
    DIRECT_MESSAGE_TYPING = 1 << 14
    MESSAGE_CONTENT = 1 << 15  # privilegiada
    GUILD_SCHEDULED_EVENTS = 1 << 16
    AUTO_MODERATION_CONFIGURATION = 1 << 20
    AUTO_MODERATION_EXECUTION = 1 << 21
    GUILD_MESSAGE_POLLS = 1 << 24
    DIRECT_MESSAGE_POLLS = 1 << 25


# Código usado quando NÓS fechamos a conexão para reconectar.
# Não pode ser 1000/1001: esses invalidam a sessão no Discord.
RECONNECT_CLOSE_CODE = 4000

# Close codes após os quais reconectar é inútil.
FATAL_CLOSE_CODES = {
    4004: "Autenticação falhou (token inválido)",
    4010: "Shard inválido",
    4011: "Sharding obrigatório",
    4012: "Versão da API inválida",
    4013: "Intent(s) inválida(s)",
    4014: "Intent(s) não permitida(s): habilite no Developer Portal",
}

# Após estes, reconecta mas com sessão NOVA (Identify), sem Resume.
NON_RESUMABLE_CLOSE_CODES = frozenset({1000, 1001, 4007, 4009})