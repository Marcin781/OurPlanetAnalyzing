import asyncio

from request_body_limit import RequestBodyLimitMiddleware


def run_asgi(middleware, scope, incoming):
    sent = []
    calls = {"app": 0, "receive": 0}

    async def receive():
        calls["receive"] += 1
        if incoming:
            return incoming.pop(0)
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    async def app(inner_scope, inner_receive, inner_send):
        calls["app"] += 1
        chunks = []
        while True:
            message = await inner_receive()
            if message["type"] == "http.disconnect":
                break
            chunks.append(message.get("body", b""))
            if not message.get("more_body", False):
                break
        await inner_send({"type": "http.response.start", "status": 200, "headers": []})
        await inner_send({"type": "http.response.body", "body": b"".join(chunks)})

    middleware.app = app
    asyncio.run(middleware(scope, receive, send))
    return sent, calls


def test_streamed_body_under_limit_reaches_application_unchanged():
    middleware = RequestBodyLimitMiddleware(lambda *args: None, max_body_bytes=8)
    sent, calls = run_asgi(
        middleware,
        {"type": "http", "method": "POST", "headers": []},
        [
            {"type": "http.request", "body": b"1234", "more_body": True},
            {"type": "http.request", "body": b"5678", "more_body": False},
        ],
    )
    assert calls["app"] == 1
    assert sent[-1]["body"] == b"12345678"


def test_chunked_body_over_limit_is_rejected_without_calling_application():
    middleware = RequestBodyLimitMiddleware(lambda *args: None, max_body_bytes=8)
    sent, calls = run_asgi(
        middleware,
        {"type": "http", "method": "POST", "headers": []},
        [
            {"type": "http.request", "body": b"1234", "more_body": True},
            {"type": "http.request", "body": b"56789", "more_body": False},
        ],
    )
    assert calls["app"] == 0
    assert sent[0]["status"] == 413


def test_declared_oversized_body_is_rejected_before_reading():
    middleware = RequestBodyLimitMiddleware(lambda *args: None, max_body_bytes=8)
    sent, calls = run_asgi(
        middleware,
        {"type": "http", "method": "POST", "headers": [(b"content-length", b"9")]},
        [],
    )
    assert calls["app"] == 0
    assert calls["receive"] == 0
    assert sent[0]["status"] == 413


def test_invalid_content_length_is_rejected():
    middleware = RequestBodyLimitMiddleware(lambda *args: None, max_body_bytes=8)
    sent, calls = run_asgi(
        middleware,
        {"type": "http", "method": "POST", "headers": [(b"content-length", b"nope")]},
        [],
    )
    assert calls["app"] == 0
    assert sent[0]["status"] == 400
