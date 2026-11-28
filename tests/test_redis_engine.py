"""Redis engine behaviour against fakeredis."""

import json

import pytest
import pytest_asyncio
from fakeredis.aioredis import FakeRedis

from db33studio.engines.base import EngineError
from db33studio.engines.redis import RedisEngine, _normalise_reply


@pytest_asyncio.fixture()
async def fake_redis():
    client = FakeRedis(decode_responses=True)
    try:
        yield client
    finally:
        await client.aclose()


@pytest_asyncio.fixture()
async def redis_engine(fake_redis):
    engine = RedisEngine(fake_redis, db_index=0)
    try:
        yield engine
    finally:
        await engine.close()


async def test_scan_keys_returns_types_and_total(fake_redis, redis_engine):
    await fake_redis.set("user:1", "alice")
    await fake_redis.hset("user:2", mapping={"name": "bob"})
    await fake_redis.rpush("queue", "a", "b")
    await fake_redis.sadd("tags", "x")
    await fake_redis.zadd("scores", {"alice": 10})
    await fake_redis.xadd("events", {"kind": "login"})

    page = await redis_engine.scan_keys("*")

    assert page["cursor"] == "0"
    assert page["scanned"] == 6
    assert page["total_keys"] == 6
    assert page["keys"] == sorted(page["keys"], key=lambda item: item["key"])
    types = {item["key"]: item["type"] for item in page["keys"]}
    assert types == {
        "events": "stream",
        "queue": "list",
        "scores": "zset",
        "tags": "set",
        "user:1": "string",
        "user:2": "hash",
    }


async def test_scan_keys_pattern_type_filter_and_ttl(fake_redis, redis_engine):
    await fake_redis.set("user:1", "alice")
    await fake_redis.hset("user:2", mapping={"name": "bob"})
    await fake_redis.set("other", "x")
    await fake_redis.set("user:3", "carol")
    await fake_redis.expire("user:3", 120)

    by_pattern = await redis_engine.scan_keys("user:*")
    assert {item["key"] for item in by_pattern["keys"]} == {"user:1", "user:2", "user:3"}

    by_type = await redis_engine.scan_keys("user:*", type_filter="hash")
    assert [item["key"] for item in by_type["keys"]] == ["user:2"]
    assert by_type["scanned"] == 3

    expiring = await redis_engine.scan_keys("user:3")
    assert expiring["keys"][0]["ttl_ms"] is not None
    assert expiring["keys"][0]["ttl_ms"] > 0

    plain = await redis_engine.scan_keys("user:1")
    assert plain["keys"][0]["ttl_ms"] is None


async def test_scan_keys_rejects_bad_cursor(redis_engine):
    with pytest.raises(EngineError) as error:
        await redis_engine.scan_keys("*", cursor="not-a-cursor")
    assert error.value.code == "BadRequest"


async def test_key_detail_string_with_json(fake_redis, redis_engine):
    await fake_redis.set("config", json.dumps({"retries": 3}))

    detail = await redis_engine.key_detail("config")

    assert detail["key"] == "config"
    assert detail["type"] == "string"
    assert detail["columns"] == ["Format", "Value"]
    assert detail["length"] > 0
    assert detail["has_more"] is False
    assert detail["cursor"] == ""
    assert detail["encoding"] is None
    assert detail["entries"][0]["a"] == "json"
    assert json.loads(detail["entries"][0]["b"]) == {"retries": 3}


async def test_key_detail_string_plain(fake_redis, redis_engine):
    await fake_redis.set("plain", "just text")

    detail = await redis_engine.key_detail("plain")
    assert detail["entries"] == [{"a": "text", "b": "just text"}]


async def test_key_detail_hash(fake_redis, redis_engine):
    await fake_redis.hset("user:2", mapping={"name": "bob", "email": "bob@example.test"})

    detail = await redis_engine.key_detail("user:2")

    assert detail["type"] == "hash"
    assert detail["columns"] == ["Field", "Value"]
    assert detail["entries"][0] == {"a": "email", "b": "bob@example.test"}
    assert detail["entries"][1] == {"a": "name", "b": "bob"}
    assert detail["length"] == 2
    assert detail["has_more"] is False


async def test_key_detail_list_pages_by_offset(fake_redis, redis_engine):
    await fake_redis.rpush("queue", "a", "b", "c", "d", "e")

    first = await redis_engine.key_detail("queue", cursor="0", count=2)
    assert first["columns"] == ["Index", "Value"]
    assert first["entries"] == [{"a": "0", "b": "a"}, {"a": "1", "b": "b"}]
    assert first["cursor"] == "2"
    assert first["has_more"] is True
    assert first["length"] == 5

    last = await redis_engine.key_detail("queue", cursor="4", count=2)
    assert last["entries"] == [{"a": "4", "b": "e"}]
    assert last["cursor"] == "5"
    assert last["has_more"] is False


async def test_key_detail_set(fake_redis, redis_engine):
    await fake_redis.sadd("tags", "beta", "alpha", "gamma")

    detail = await redis_engine.key_detail("tags")

    assert detail["type"] == "set"
    assert detail["columns"] == ["#", "Member"]
    assert [entry["b"] for entry in detail["entries"]] == ["alpha", "beta", "gamma"]
    assert detail["length"] == 3


async def test_key_detail_zset_is_ordered_highest_first(fake_redis, redis_engine):
    await fake_redis.zadd("scores", {"alice": 10, "bob": 25.5, "carol": 3})

    detail = await redis_engine.key_detail("scores")

    assert detail["type"] == "zset"
    assert detail["columns"] == ["Score", "Member"]
    assert detail["entries"][0] == {"a": "25.5", "b": "bob"}
    assert detail["entries"][1] == {"a": "10", "b": "alice"}
    assert detail["entries"][2] == {"a": "3", "b": "carol"}


async def test_key_detail_stream(fake_redis, redis_engine):
    await fake_redis.xadd("events", {"kind": "login", "user": "alice"})
    await fake_redis.xadd("events", {"kind": "logout"})

    detail = await redis_engine.key_detail("events")

    assert detail["type"] == "stream"
    assert detail["columns"] == ["Entry ID", "Fields"]
    assert len(detail["entries"]) == 2
    assert detail["entries"][0]["a"]
    assert "kind=logout" in detail["entries"][0]["b"]
    assert detail["length"] == 2
    assert detail["has_more"] is False
    assert detail["cursor"] == ""

    capped = await redis_engine.key_detail("events", count=1)
    assert capped["has_more"] is True


async def test_key_detail_missing_key(redis_engine):
    detail = await redis_engine.key_detail("does:not:exist")

    assert detail["type"] == "none"
    assert detail["entries"] == []
    assert detail["columns"] == []
    assert detail["has_more"] is False


async def test_execute_command_normalisation(fake_redis, redis_engine):
    await fake_redis.set("k", "v")

    get = await redis_engine.execute_command("GET k")
    assert get["result_type"] == "string"
    assert get["value"] == "v"

    increment = await redis_engine.execute_command("INCR counter")
    assert increment["result_type"] == "integer"
    assert increment["value"] == 1

    missing = await redis_engine.execute_command("GET no:such:key")
    assert missing["result_type"] == "nil"
    assert missing["value"] is None

    await fake_redis.rpush("list", "a", "b")
    array = await redis_engine.execute_command("LRANGE list 0 -1")
    assert array["result_type"] == "array"
    assert array["value"] == ["a", "b"]

    await fake_redis.hset("hash", mapping={"field": "value"})
    mapping = await redis_engine.execute_command("HGETALL hash")
    assert mapping["result_type"] == "array"
    assert mapping["value"] == ["field: value"]

    assert get["duration_ms"] >= 0


def test_normalise_reply_status_and_nested_arrays():
    # fakeredis turns "OK" replies into booleans, so the status branch is
    # covered directly instead of through a command round trip.
    assert _normalise_reply("OK") == ("status", "OK", False)
    assert _normalise_reply(None) == ("nil", None, False)
    assert _normalise_reply(True) == ("integer", 1, False)

    result_type, value, truncated = _normalise_reply(["a", ["b", 2]])
    assert result_type == "array"
    assert value == ["a", ["b", 2]]
    assert truncated is False


async def test_execute_command_blocks_admin_commands(redis_engine):
    with pytest.raises(EngineError) as error:
        await redis_engine.execute_command("FLUSHALL")
    assert error.value.code == "BadRequest"


async def test_run_sql_wraps_a_command(fake_redis, redis_engine):
    await fake_redis.set("probe", "yes")

    results = await redis_engine.run_sql("GET probe")

    assert len(results) == 1
    statement = results[0]
    assert statement.command == "GET"
    assert statement.columns == [{"name": "result", "data_type": "string"}]
    assert statement.rows == [{"result": "yes"}]
    assert statement.row_count == 1


async def test_set_ttl_and_persist(fake_redis, redis_engine):
    await fake_redis.set("k", "v")

    await redis_engine.set_ttl("k", 120)
    assert await fake_redis.ttl("k") > 0

    await redis_engine.set_ttl("k", 0)
    assert await fake_redis.ttl("k") == -1

    with pytest.raises(EngineError):
        await redis_engine.set_ttl("missing", 10)


async def test_rename_key(fake_redis, redis_engine):
    await fake_redis.set("old", "v")

    await redis_engine.rename_key("old", "new")
    assert await fake_redis.exists("new") == 1
    assert await fake_redis.exists("old") == 0

    with pytest.raises(EngineError) as same:
        await redis_engine.rename_key("new", "new")
    assert same.value.code == "BadRequest"

    with pytest.raises(EngineError):
        await redis_engine.rename_key("missing", "other")

    await fake_redis.set("taken", "x")
    with pytest.raises(EngineError) as exists:
        await redis_engine.rename_key("new", "taken")
    assert "already exists" in exists.value.message


async def test_delete_key(fake_redis, redis_engine):
    await fake_redis.set("k", "v")

    assert await redis_engine.delete_key("k") is True
    assert await redis_engine.delete_key("k") is False


async def test_table_endpoints_are_rejected(redis_engine):
    with pytest.raises(EngineError) as data_error:
        await redis_engine.table_data(None, "x")
    assert data_error.value.code == "BadRequest"

    with pytest.raises(EngineError) as structure_error:
        await redis_engine.table_structure(None, "x")
    assert structure_error.value.code == "BadRequest"


async def test_close_is_idempotent(fake_redis):
    engine = RedisEngine(fake_redis, db_index=0)
    await engine.close()
    await engine.close()

    with pytest.raises(EngineError):
        await engine.execute_command("PING")
