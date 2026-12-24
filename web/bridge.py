"""Calls the FastAPI app directly, without a web server or threads.

Used in two places: inside Pyodide in the visitor's browser (web/backend-worker.js), and by
scripts/build_site.py to export static copies of API responses.
"""

from __future__ import annotations

import anyio.to_thread


async def _run_inline(func, *args, **_):
    return func(*args)


def use_inline_threads() -> None:
    """Browsers cannot start Python threads, so run FastAPI's synchronous endpoints inline."""
    anyio.to_thread.run_sync = _run_inline


async def call(app, method: str, target: str, body: str | None = None) -> tuple[int, str]:
    """Send one request to an ASGI app and return (status, response text)."""
    path, _, query = target.partition("?")
    payload = (body or "").encode()
    headers = [(b"host", b"localhost"), (b"accept", b"application/json")]
    if body is not None:
        headers += [(b"content-type", b"application/json"), (b"content-length", str(len(payload)).encode())]
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
        "path": path, "raw_path": path.encode(), "query_string": query.encode(), "root_path": "",
        "headers": headers, "client": ("127.0.0.1", 0), "server": ("localhost", 80),
    }  # fmt: skip
    status, chunks = 0, []

    async def receive():
        return {"type": "http.request", "body": payload, "more_body": False}

    async def send(message):
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))

    try:
        await app(scope, receive, send)
    except Exception:  # Starlette sends the 500 response, then re-raises for the server to log
        if not status:
            raise
    return status, b"".join(chunks).decode()
