import asyncio
import json

import httpx
import pytest

from discord_gateway import DiscordHTTPError, RestClient

TOKEN = "rest-token-value"


def run(coro):
    return asyncio.run(coro)


def make(handler, sleeps=None):
    async def fake_sleep(seconds):
        if sleeps is not None:
            sleeps.append(seconds)

    return RestClient(
        TOKEN,
        transport=httpx.MockTransport(handler),
        sleep=fake_sleep,
    )


def test_send_message_request_shape():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["auth"] = request.headers.get("Authorization")
        seen["ua"] = request.headers.get("User-Agent")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"id": "55"})

    rest = make(handler)
    result = run(rest.send_message(123, "olá", reply_to_message_id=7))

    assert result == {"id": "55"}
    assert seen["path"] == "/api/v10/channels/123/messages"
    assert seen["auth"] == f"Bot {TOKEN}"
    assert seen["ua"].startswith("DiscordBot (")
    assert seen["body"]["content"] == "olá"
    assert seen["body"]["allowed_mentions"] == {"parse": []}
    assert seen["body"]["message_reference"]["message_id"] == "7"


def test_retries_on_429_using_retry_after():
    calls = {"n": 0}
    sleeps = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(
                429, json={"message": "rl", "retry_after": 0.5}
            )
        return httpx.Response(200, json={"id": "1"})

    rest = make(handler, sleeps)
    result = run(rest.send_message(123, "oi"))

    assert result == {"id": "1"}
    assert calls["n"] == 2
    assert sleeps == [0.5]


def test_http_error_is_raised_with_discord_code():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403, json={"code": 50013, "message": "Missing Permissions"}
        )

    rest = make(handler)
    with pytest.raises(DiscordHTTPError) as exc_info:
        run(rest.send_message(123, "oi"))

    assert exc_info.value.status == 403
    assert exc_info.value.code == 50013


def test_5xx_is_not_retried_to_avoid_duplicate_posts():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(500, json={"message": "boom"})

    rest = make(handler)
    with pytest.raises(DiscordHTTPError):
        run(rest.send_message(123, "oi"))

    assert calls["n"] == 1


@pytest.mark.parametrize("channel_id", ["abc", "1/../2", "", "12 3"])
def test_rejects_invalid_channel_id(channel_id):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"id": "1"})

    rest = make(handler)
    with pytest.raises(ValueError):
        run(rest.send_message(channel_id, "oi"))


@pytest.mark.parametrize("content", ["", "a" * 2001])
def test_rejects_invalid_content(content):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"id": "1"})

    rest = make(handler)
    with pytest.raises(ValueError):
        run(rest.send_message(123, content))