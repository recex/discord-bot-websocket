import asyncio
import json

import pytest
from websockets.exceptions import ConnectionClosed
from websockets.frames import Close

from discord_gateway import (
    AuthenticationError,
    ExponentialBackoff,
    GatewayClient,
    Intents,
    IntentsError,
)
from discord_gateway.constants import GATEWAY_URL

TOKEN = "test-token-value"


def frame(op, d=None, s=None, t=None):
    return json.dumps({"op": op, "d": d, "s": s, "t": t})


def hello(ms=60000):
    return frame(10, {"heartbeat_interval": ms})


def ready(s=1):
    return frame(
        0,
        {"session_id": "abc", "resume_gateway_url": "wss://resume.example",
         "user": {"id": "1", "username": "bot"}},
        s=s, t="READY",
    )


def closed(code):
    return ConnectionClosed(Close(code, "test"), None)


class FakeWebSocket:
    def __init__(self, script, auto_ack=False, echo_close_code=None):
        self._queue = asyncio.Queue()
        for item in script:
            self._queue.put_nowait(item)
        self.sent = []
        self.close_args = None
        self.auto_ack = auto_ack
        # Se definido, o "servidor" responde ao nosso close com ESTE código.
        self.echo_close_code = echo_close_code

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def recv(self):
        item = await self._queue.get()
        if isinstance(item, BaseException):
            raise item
        return item

    async def send(self, data):
        msg = json.loads(data)
        self.sent.append(msg)
        if self.auto_ack and msg["op"] == 1:
            self._queue.put_nowait(frame(11))

    async def close(self, code=1000, reason=""):
        if self.close_args is None:
            self.close_args = (code, reason)
        reply = self.echo_close_code if self.echo_close_code is not None else code
        self._queue.put_nowait(closed(reply))


class FakeServer:
    def __init__(self, *scripts, auto_ack=False, echo_close_code=None):
        self.scripts = list(scripts)
        self.auto_ack = auto_ack
        self.echo_close_code = echo_close_code
        self.urls = []
        self.sockets = []

    def __call__(self, url):
        self.urls.append(url)
        ws = FakeWebSocket(
            self.scripts.pop(0) if self.scripts else [],
            self.auto_ack,
            self.echo_close_code,
        )
        self.sockets.append(ws)
        return ws


def make_client(server):
    return GatewayClient(
        TOKEN,
        intents=Intents.GUILDS,
        connect=server,
        backoff=ExponentialBackoff(base=0.001, maximum=0.002),
        invalid_session_delay=(0, 0),
    )


async def until(predicate, timeout=2.0):
    async def poll():
        while not predicate():
            await asyncio.sleep(0.005)

    await asyncio.wait_for(poll(), timeout)


async def stop(client, runner):
    await client.close()
    await asyncio.wait_for(runner, 2)


def test_identify_after_hello():
    async def scenario():
        server = FakeServer([hello()])
        client = make_client(server)
        runner = asyncio.create_task(client.run())
        await until(lambda: server.sockets and server.sockets[0].sent)
        await stop(client, runner)
        msg = server.sockets[0].sent[0]
        assert msg["op"] == 2
        assert msg["d"]["token"] == TOKEN
        assert msg["d"]["intents"] == int(Intents.GUILDS)
        assert server.urls[0] == GATEWAY_URL

    asyncio.run(scenario())


def test_dispatch_and_resume_after_abnormal_close():
    async def scenario():
        server = FakeServer(
            [hello(), ready(1),
             frame(0, {"id": "9", "content": "hi"}, s=2, t="MESSAGE_CREATE"),
             closed(1006)],
            [hello(), frame(0, {}, s=3, t="RESUMED")],
        )
        client = make_client(server)
        received, resumed = [], asyncio.Event()

        @client.on("MESSAGE_CREATE")
        async def on_msg(d):
            received.append(d)

        @client.on("RESUMED")
        async def on_resumed(d):
            resumed.set()

        runner = asyncio.create_task(client.run())
        await asyncio.wait_for(resumed.wait(), 2)
        await stop(client, runner)

        assert received == [{"id": "9", "content": "hi"}]
        assert server.urls[1] == "wss://resume.example/?v=10&encoding=json"
        assert server.sockets[1].sent[0] == {
            "op": 6, "d": {"token": TOKEN, "session_id": "abc", "seq": 2}
        }
        assert client.session_id == "abc"
        assert client.sequence == 3

    asyncio.run(scenario())


@pytest.mark.parametrize("code", [4007, 4009, 1000])
def test_non_resumable_close_starts_new_session(code):
    async def scenario():
        server = FakeServer([hello(), ready(1), closed(code)], [hello()])
        client = make_client(server)
        runner = asyncio.create_task(client.run())
        await until(lambda: len(server.sockets) >= 2 and server.sockets[1].sent)
        await stop(client, runner)
        assert server.urls[1] == GATEWAY_URL
        assert server.sockets[1].sent[0]["op"] == 2

    asyncio.run(scenario())


def test_fatal_4004_raises_authentication_error():
    async def scenario():
        client = make_client(FakeServer([hello(), closed(4004)]))
        await asyncio.wait_for(client.run(), 2)

    with pytest.raises(AuthenticationError):
        asyncio.run(scenario())


def test_fatal_4014_raises_intents_error():
    async def scenario():
        client = make_client(FakeServer([hello(), closed(4014)]))
        await asyncio.wait_for(client.run(), 2)

    with pytest.raises(IntentsError):
        asyncio.run(scenario())


def test_invalid_session_false_reidentifies():
    async def scenario():
        server = FakeServer([hello(), ready(1), frame(9, False)])
        client = make_client(server)
        runner = asyncio.create_task(client.run())
        await until(lambda: server.sockets and len(server.sockets[0].sent) >= 2)
        await stop(client, runner)
        assert [m["op"] for m in server.sockets[0].sent[:2]] == [2, 2]

    asyncio.run(scenario())


def test_invalid_session_true_resumes():
    async def scenario():
        server = FakeServer([hello(), ready(1), frame(9, True)])
        client = make_client(server)
        runner = asyncio.create_task(client.run())
        await until(lambda: server.sockets and len(server.sockets[0].sent) >= 2)
        await stop(client, runner)
        assert [m["op"] for m in server.sockets[0].sent[:2]] == [2, 6]

    asyncio.run(scenario())


def test_reconnect_opcode_closes_with_4000_and_resumes():
    async def scenario():
        server = FakeServer([hello(), ready(1), frame(7)], [hello()])
        client = make_client(server)
        runner = asyncio.create_task(client.run())
        await until(lambda: len(server.sockets) >= 2 and server.sockets[1].sent)
        await stop(client, runner)
        assert server.sockets[0].close_args[0] == 4000
        assert server.urls[1] == "wss://resume.example/?v=10&encoding=json"
        assert server.sockets[1].sent[0]["op"] == 6

    asyncio.run(scenario())


def test_reconnect_opcode_keeps_session_even_if_server_echoes_1000():
    """Se o servidor responder ao nosso close com 1000, a sessão NÃO deve ser descartada."""

    async def scenario():
        server = FakeServer(
            [hello(), ready(1), frame(7)], [hello()], echo_close_code=1000
        )
        client = make_client(server)
        runner = asyncio.create_task(client.run())
        await until(lambda: len(server.sockets) >= 2 and server.sockets[1].sent)
        await stop(client, runner)
        assert server.urls[1] == "wss://resume.example/?v=10&encoding=json"
        assert server.sockets[1].sent[0]["op"] == 6

    asyncio.run(scenario())


def test_server_heartbeat_request_is_answered_with_sequence():
    async def scenario():
        server = FakeServer([hello(), ready(1), frame(1)])
        client = make_client(server)
        runner = asyncio.create_task(client.run())
        await until(lambda: server.sockets and any(m["op"] == 1 for m in server.sockets[0].sent))
        await stop(client, runner)
        assert {"op": 1, "d": 1} in server.sockets[0].sent

    asyncio.run(scenario())


def test_missing_ack_triggers_reconnect():
    async def scenario():
        server = FakeServer([hello(20)], [])
        client = make_client(server)
        runner = asyncio.create_task(client.run())
        await until(lambda: server.sockets and server.sockets[0].close_args is not None)
        await until(lambda: len(server.urls) >= 2)
        await stop(client, runner)
        assert server.sockets[0].close_args[0] == 4000

    asyncio.run(scenario())


def test_ack_keeps_connection_alive_and_sets_latency():
    async def scenario():
        server = FakeServer([hello(20)], auto_ack=True)
        client = make_client(server)
        runner = asyncio.create_task(client.run())
        await until(lambda: client.latency is not None)
        await asyncio.sleep(0.1)
        assert server.sockets[0].close_args is None  # nenhum zumbi detectado
        await stop(client, runner)

    asyncio.run(scenario())


def test_handler_exception_does_not_stop_processing():
    async def scenario():
        server = FakeServer([
            hello(), ready(1),
            frame(0, {"n": 1}, s=2, t="X"),
            frame(0, {"n": 2}, s=3, t="X"),
        ])
        client = make_client(server)
        seen = []

        @client.on("X")
        async def handler(d):
            seen.append(d["n"])
            if d["n"] == 1:
                raise RuntimeError("boom")

        runner = asyncio.create_task(client.run())
        await until(lambda: seen == [1, 2])
        await stop(client, runner)

    asyncio.run(scenario())


def test_on_rejects_sync_function():
    client = make_client(FakeServer())
    with pytest.raises(TypeError):
        client.on("READY")(lambda d: None)