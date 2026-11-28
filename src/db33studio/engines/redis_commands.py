"""Turn a typed Redis command into an argv list, and reject admin commands.

Pure functions only (no redis import) so the tokenizer is unit-testable and can
be shared by ``RedisEngine.run_sql`` and the command endpoint.
"""

from __future__ import annotations

from .base import EngineError

#: Commands the command bar must never send. Everything here either destroys
#: data, reconfigures the server or runs server-side code.
BLOCKED_COMMANDS = frozenset(
    {
        "ACL",
        "BGSAVE",
        "CONFIG",
        "DEBUG",
        "EVAL",
        "EVALSHA",
        "FLUSHALL",
        "FLUSHDB",
        "FUNCTION",
        "MIGRATE",
        "MODULE",
        "MONITOR",
        "REPLICAOF",
        "SAVE",
        "SCRIPT",
        "SHUTDOWN",
        "SLAVEOF",
    }
)

_ESCAPES = {
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "b": "\b",
    "a": "\a",
    "f": "\f",
    "0": "\0",
}


def _decode_escape(char: str) -> str:
    return _ESCAPES.get(char, char)


def _read_quoted(text: str, index: int, quote: str) -> tuple[int, str]:
    """Decode the quoted token that starts at ``index``; return (end, value)."""
    position = index + 1
    length = len(text)
    chunks: list[str] = []

    while position < length:
        char = text[position]
        if char == "\\" and position + 1 < length:
            chunks.append(_decode_escape(text[position + 1]))
            position += 2
            continue
        if char == quote:
            return position + 1, "".join(chunks)
        chunks.append(char)
        position += 1

    raise EngineError(f"unterminated {quote} quote in command", code="BadRequest")


def tokenize_command(text: str) -> list[str]:
    """Split a command line into arguments the way redis-cli does.

    Whitespace separates arguments, single and double quotes group them, and a
    backslash escapes the next character both inside and outside quotes.
    """
    if not isinstance(text, str) or not text.strip():
        raise EngineError("command is required", code="BadRequest")

    tokens: list[str] = []
    current: list[str] = []
    started = False
    index = 0
    length = len(text)

    while index < length:
        char = text[index]

        if char.isspace():
            if started:
                tokens.append("".join(current))
                current = []
                started = False
            index += 1
            continue

        if char in ("'", '"'):
            index, value = _read_quoted(text, index, char)
            current.append(value)
            started = True
            continue

        if char == "\\":
            if index + 1 >= length:
                raise EngineError(
                    "command ends with a dangling backslash", code="BadRequest"
                )
            current.append(_decode_escape(text[index + 1]))
            started = True
            index += 2
            continue

        current.append(char)
        started = True
        index += 1

    if started:
        tokens.append("".join(current))
    if not tokens:
        raise EngineError("command is required", code="BadRequest")
    return tokens


def validate_command(tokens: list[str]) -> list[str]:
    """Reject empty and blocked commands, return the argv unchanged."""
    if not tokens:
        raise EngineError("command is required", code="BadRequest")
    name = tokens[0].strip().upper()
    if name in BLOCKED_COMMANDS:
        raise EngineError(f"command {name} is not allowed", code="BadRequest")
    return tokens
