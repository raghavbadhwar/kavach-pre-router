import asyncio

import pytest

from kavach_prerouter.app import ResponsePolicy


def run(app, *, query=b"", qualified=True):
    messages = []

    async def send(message):
        messages.append(message)

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    scope = {"type": "http", "method": "POST", "path": "/", "query_string": query}
    asyncio.run(ResponsePolicy(app, qualified)(scope, receive, send))
    return messages


def test_cache_and_error_headers_apply_before_http_body():
    async def confidential(scope, receive, send):
        raise ValueError("fictional-private-value")

    failed = run(confidential)
    assert failed[0]["status"] == 500
    assert (b"cache-control", b"no-store") in failed[0]["headers"]
    assert b"fictional-private-value" not in failed[1]["body"]
    assert run(confidential, query=b"private=value")[0]["status"] == 400

    async def success(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": [(b"cache-control", b"public")]})
        await send({"type": "http.response.body", "body": b"first", "more_body": True})
        await send({"type": "http.response.body", "body": b"second", "more_body": False})

    result = run(success)
    assert result[0]["headers"] == [(b"cache-control", b"no-store")]
    assert [item["body"] for item in result[1:]] == [b"first", b"second"]
    assert run(success, qualified=False)[0]["headers"] == [(b"cache-control", b"public")]


def test_interrupted_stream_has_one_status_and_a_sanitized_exception():
    frames = []

    async def interrupted(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        frames.append("started")
        raise ValueError("fictional-private-fragment")

    with pytest.raises(RuntimeError, match="Gateway response interrupted") as failure:
        run(interrupted)
    assert frames == ["started"]
    assert failure.value.__context__ is None
