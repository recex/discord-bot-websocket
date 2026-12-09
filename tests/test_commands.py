import importlib.util
import pathlib

MODULE_PATH = (
    pathlib.Path(__file__).parent.parent / "examples" / "command_bot.py"
)

spec = importlib.util.spec_from_file_location("command_bot", MODULE_PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

reply = mod.build_reply


def test_ping_with_latency():
    assert reply("!ping", latency=0.0421) == "pong (42 ms)"


def test_ping_without_latency():
    assert reply("!ping", latency=None) == "pong"


def test_commands_are_case_insensitive():
    assert reply("!PING", latency=None) == "pong"


def test_echo_repeats_text():
    assert reply("!echo oi  mundo", latency=None) == "oi  mundo"


def test_echo_without_text_shows_usage():
    assert "Uso" in reply("!echo", latency=None)


def test_echo_is_truncated_to_2000_characters():
    result = reply("!echo " + "a" * 5000, latency=None)
    assert len(result) == 2000


def test_time_format():
    import re

    result = reply("!time", latency=None)
    assert re.search(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d UTC", result)


def test_info_shows_bot_data_only():
    result = reply("!info", latency=None, bot_name="meubot")
    assert "online há" in result


def test_help_lists_commands():
    assert "!ping" in reply("!help", latency=None)


def test_unknown_command_returns_none():
    assert reply("!xyz", latency=None) is None


def test_plain_text_returns_none():
    assert reply("oi", latency=None) is None