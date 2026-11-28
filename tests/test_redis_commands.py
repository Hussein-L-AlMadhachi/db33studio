"""The Redis command tokenizer and the blocked-command list."""

import pytest

from db33studio.engines.base import EngineError
from db33studio.engines.redis_commands import (
    BLOCKED_COMMANDS,
    tokenize_command,
    validate_command,
)


def test_simple_and_whitespace_separated_tokens():
    assert tokenize_command("GET user:1") == ["GET", "user:1"]
    assert tokenize_command("  SET \t k   v  ") == ["SET", "k", "v"]


def test_quoted_tokens_keep_spaces():
    assert tokenize_command('SET greeting "hello world"') == [
        "SET",
        "greeting",
        "hello world",
    ]
    assert tokenize_command("SET greeting 'good morning'") == [
        "SET",
        "greeting",
        "good morning",
    ]
    assert tokenize_command('SET k ""') == ["SET", "k", ""]


def test_escapes_inside_and_outside_quotes():
    assert tokenize_command(r'SET k "line\nbreak"') == ["SET", "k", "line\nbreak"]
    assert tokenize_command(r'SET k "quote\"inside"') == [
        "SET",
        "k",
        'quote"inside',
    ]
    assert tokenize_command(r"SET k hello\ world") == ["SET", "k", "hello world"]


def test_quotes_can_be_concatenated_with_plain_text():
    assert tokenize_command('SET k pre"mid dle"post') == ["SET", "k", "premid dlepost"]


def test_tokenizer_errors():
    with pytest.raises(EngineError) as unterminated:
        tokenize_command('GET "unclosed')
    assert unterminated.value.code == "BadRequest"
    assert "unterminated" in unterminated.value.message

    with pytest.raises(EngineError) as dangling:
        tokenize_command("GET key\\")
    assert dangling.value.code == "BadRequest"

    for empty in ("", "   ", "\n\t "):
        with pytest.raises(EngineError) as error:
            tokenize_command(empty)
        assert error.value.code == "BadRequest"


@pytest.mark.parametrize("command", sorted(BLOCKED_COMMANDS))
def test_every_blocked_command_is_rejected(command: str):
    with pytest.raises(EngineError) as error:
        validate_command(tokenize_command(f"{command} anything"))
    assert error.value.code == "BadRequest"
    assert command in error.value.message


def test_blocked_check_is_case_insensitive():
    with pytest.raises(EngineError):
        validate_command(tokenize_command("config get maxmemory"))
    with pytest.raises(EngineError):
        validate_command(["FlUsHaLl"])


def test_allowed_commands_pass_through():
    tokens = tokenize_command("HGETALL user:1")
    assert validate_command(tokens) is tokens

    with pytest.raises(EngineError) as error:
        validate_command([])
    assert error.value.code == "BadRequest"
