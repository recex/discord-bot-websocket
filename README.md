# discord-bot-websocket

Cliente do **Discord Gateway v10** via WebSocket, escrito em Python **sem usar discord.py**. Dependências: `websockets` e `httpx` (ambas em Python puro).

## Status de verificação

Esta tabela só deve ser preenchida depois de comprovar cada item.

| Item | Status |
|------|--------|
| Testes automatizados passando (`pytest -v`) | ⬜ |
| Conexão real com o Gateway do Discord (bot de teste) | ⬜ |
| Funcionamento no Termux | ⬜ |

## Implementado

- Conexão ao Gateway v10 (JSON)
- Identify
- Heartbeat com jitter inicial
- Detecção de Heartbeat ACK ausente (reconecta)
- Resume de sessão
- Reconnect (opcode 7)
- Invalid Session (opcode 9)
- Reconexão automática com backoff exponencial
- Códigos de fechamento fatais (4004 e 4010 a 4014) com erros específicos
- Handlers por evento com `@client.on("EVENTO")`
- Envio de mensagens via REST, com retry em 429 (rate limit)
- Redação do token nos logs

## Não implementado

- Sharding
- Compressão zlib-stream
- Cache de servidores/usuários
- Rate limit das mensagens enviadas ao Gateway
- Voz
- Slash commands
- REST: existem apenas `send_message` e um `request` genérico

## Instalação

Requer **Python 3.11 ou superior**.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
```

No Termux:

```bash
pkg install python
```

e depois os mesmos comandos acima. (Ainda não verificado no Termux.)

## Token

1. Acesse o [Discord Developer Portal](https://discord.com/developers/applications).
2. Escolha sua aplicação, vá em **Bot** e clique em **Reset Token**.
3. Em **Bot → Privileged Gateway Intents**, ative **MESSAGE CONTENT INTENT** (necessário para os comandos com `!`).
4. Defina o token numa variável de ambiente:

```bash
export DISCORD_BOT_TOKEN="seu-token-aqui"
```

Ou use um arquivo `.env`:

```bash
cp .env.example .env
# edite o .env e coloque o token
set -a; . ./.env; set +a
```

**Nunca** faça commit do token nem do `.env`. Se o token foi publicado por engano, resete-o imediatamente no Developer Portal.

## Exemplos

```bash
# Bot mínimo que responde "pong"
python examples/ping_bot.py

# Bot de comandos: !ping !help !info !echo !time
python examples/command_bot.py

# Enviar uma mensagem por REST
python examples/send_message.py CHANNEL_ID "texto da mensagem"
```

## Testes

```bash
pip install -r requirements-dev.txt
pytest -v
```

Os testes não acessam a internet nem o Discord (usam conexões e transporte HTTP simulados).

## Erros comuns

| Sintoma | Causa provável |
|---------|----------------|
| Fechamento com código **4004** | Token inválido |
| Fechamento com código **4014** | Intent privilegiada não habilitada (ative o MESSAGE CONTENT INTENT no Developer Portal) |

## Segurança

- O token fica dentro de uma classe `Token` cujo `repr`/`str` é mascarado.
- Os logs passam por um filtro que remove o token registrado.
- `allowed_mentions` vazio por padrão: o bot não dispara `@everyone`/`@here`.
- IDs de canal/mensagem são validados antes de montar a URL.
- Evite o nível `DEBUG` em produção.