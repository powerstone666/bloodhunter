"""Raw HTTP replay and synchronized request racing for authorized targets."""

from __future__ import annotations

import asyncio
import io
import json
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from pathlib import Path
from threading import Barrier
from typing import Any
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request

from agents import RunContextWrapper, function_tool
from caido_sdk_client import BaseError
from caido_sdk_client.types import ConnectionInfoInput

from strix.core.action_approvals import check_action
from strix.tools.proxy import caido_api
from strix.tools.proxy.tools import _call, _ctx_client, _err, _no_client
from strix.tools.scope import scope_error


_MAX_RAW_REQUEST_BYTES = 64 * 1024
_MAX_RACE_BODY_BYTES = 64 * 1024
_MAX_RACE_REQUESTS = 32
_MAX_RACE_RESPONSE_BYTES = 4096
_MAX_RESPONSE_PREVIEW_BYTES = 512
_HTTP_METHOD_RE = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$")


def _error(message: str) -> str:
    return json.dumps({"success": False, "error": message}, ensure_ascii=False)


def _http_target(url: str) -> tuple[str, int, bool]:
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise ValueError(f"Invalid HTTP URL: {exc}") from exc
    if parsed.scheme.lower() not in {"http", "https"} or not host:
        raise ValueError("URL must be an absolute http:// or https:// URL.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("URL credentials are not allowed; provide credentials in request headers.")
    is_tls = parsed.scheme.lower() == "https"
    resolved_port = port if port is not None else (443 if is_tls else 80)
    if not 1 <= resolved_port <= 65535:
        raise ValueError("URL port must be between 1 and 65535.")
    return host, resolved_port, is_tls


def _target_label(url: str) -> str:
    parsed = urlsplit(url)
    return f"{parsed.netloc}{parsed.path or '/'}"


def _prepare_raw_target(
    ctx: RunContextWrapper,
    url: Any,
) -> tuple[tuple[str, int, bool] | None, str | None]:
    if not isinstance(url, str):
        return None, "url must be a string."
    try:
        target = _http_target(url)
    except ValueError as exc:
        return None, str(exc)
    if error := scope_error(ctx, url):
        return None, error
    return target, None


def _encode_raw_request(raw_request: Any) -> tuple[bytes | None, str | None]:
    if not isinstance(raw_request, str):
        return None, "raw_request must be a string."
    try:
        raw = raw_request.encode("latin-1")
    except UnicodeEncodeError:
        return None, "raw_request must contain only Latin-1 characters."
    if not raw:
        return None, "raw_request must not be empty."
    if len(raw) > _MAX_RAW_REQUEST_BYTES:
        return None, f"raw_request exceeds {_MAX_RAW_REQUEST_BYTES} bytes."
    return raw, None


def _validate_race_request(
    ctx: RunContextWrapper,
    item: dict[str, Any],
) -> tuple[Request, dict[str, str]]:
    url = item.get("url")
    method = item.get("method", "GET")
    headers = item.get("headers", {})
    body = item.get("body")
    if not isinstance(url, str):
        raise TypeError("Each request requires a string url.")
    _http_target(url)
    if error := scope_error(ctx, url):
        raise ValueError(error)
    if not isinstance(method, str) or not _HTTP_METHOD_RE.fullmatch(method):
        raise ValueError(f"Invalid HTTP method for {_target_label(url)}.")
    if not isinstance(headers, dict) or any(
        not isinstance(name, str) or not isinstance(value, str) for name, value in headers.items()
    ):
        raise TypeError("Request headers must be a string-to-string object.")
    if any(
        not name
        or any(char in name for char in "\r\n:")
        or any(char in value for char in "\r\n\x00")
        for name, value in headers.items()
    ):
        raise ValueError("Request header names and values must not contain framing characters.")
    if body is not None and not isinstance(body, str):
        raise TypeError("Request body must be a string or null.")
    body_bytes = body.encode("utf-8") if isinstance(body, str) else None
    if body_bytes is not None and len(body_bytes) > _MAX_RACE_BODY_BYTES:
        raise ValueError(f"Request body exceeds {_MAX_RACE_BODY_BYTES} bytes.")
    try:
        request = Request(  # noqa: S310
            url, data=body_bytes, headers=headers, method=method.upper()
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid request for {_target_label(url)}: {exc}") from exc
    return request, {
        "url": _target_label(url),
        "method": method.upper(),
    }


def _request_path(url: str) -> str:
    parsed = urlsplit(url)
    path = parsed.path or "/"
    return f"{path}?{parsed.query}" if parsed.query else path


def _open_connection(url: str) -> tuple[HTTPConnection, str]:
    host, port, is_tls = _http_target(url)
    conn_cls = HTTPSConnection if is_tls else HTTPConnection
    return conn_cls(host, port, timeout=15), _request_path(url)


def _send_race_request(
    conn: HTTPConnection,
    request: Request,
    path: str,
    barrier: Barrier,
) -> tuple[str, int, bytes]:
    method = request.get_method()
    headers = dict(request.headers)
    body = request.data if isinstance(request.data, (bytes, bytearray)) else None
    has_last_byte = body is not None and len(body) > 0
    conn.connect()
    if has_last_byte and body is not None:
        conn.putrequest(method, path)
        for name, value in headers.items():
            conn.putheader(name, value)
        if not any(name.lower() == "content-length" for name in headers):
            conn.putheader("Content-Length", str(len(body)))
        conn.endheaders()
        if len(body) > 1:
            conn.send(body[:-1])
        barrier.wait(timeout=10)
        conn.send(body[-1:])
        sync_mode = "last_byte"
    else:
        barrier.wait(timeout=10)
        conn.request(method, path, body=body, headers=headers)
        sync_mode = "preconnect"
    response = conn.getresponse()
    return sync_mode, response.status, response.read(_MAX_RACE_RESPONSE_BYTES)


def _race_one(request: Request, barrier: Barrier) -> dict[str, Any]:
    started = time.perf_counter()
    conn: HTTPConnection | None = None
    try:
        conn, path = _open_connection(request.full_url)
        sync_mode, status, body = _send_race_request(conn, request, path, barrier)
        return {
            "status": status,
            "sync_mode": sync_mode,
            "elapsed_ms": round((time.perf_counter() - started) * 1000),
            "sampled_body_bytes": len(body),
            "body_preview": body[:_MAX_RESPONSE_PREVIEW_BYTES].decode(
                "utf-8", errors="replace"
            ),
            "body_sample_truncated": len(body) == _MAX_RACE_RESPONSE_BYTES,
        }
    except (HTTPException, OSError, TimeoutError, URLError, ValueError, RuntimeError) as exc:
        return {
            "error": f"{type(exc).__name__}: {exc}",
            "elapsed_ms": round((time.perf_counter() - started) * 1000),
        }
    finally:
        if conn is not None:
            conn.close()


def _run_race_sync(requests: list[Request]) -> list[dict[str, Any]]:
    barrier = Barrier(len(requests))
    copies = [
        Request(  # noqa: S310
            request.full_url,
            data=request.data,
            headers=dict(request.headers),
            method=request.get_method(),
        )
        for request in requests
    ]
    with ThreadPoolExecutor(max_workers=len(copies)) as executor:
        return list(executor.map(lambda request: _race_one(request, barrier), copies))


_SANDBOX_RACE_SCRIPT = """
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from threading import Barrier
from urllib.parse import urlsplit

MAX_RESPONSE_BYTES = 4096
MAX_PREVIEW_BYTES = 512

def run_one(item, barrier):
    started = time.perf_counter()
    conn = None
    try:
        parsed = urlsplit(item["url"])
        is_tls = parsed.scheme.lower() == "https"
        port = parsed.port if parsed.port is not None else (443 if is_tls else 80)
        path = (parsed.path or "/") + (f"?{parsed.query}" if parsed.query else "")
        headers = dict(item.get("headers") or {})
        body_raw = item.get("body")
        body = body_raw.encode("utf-8") if isinstance(body_raw, str) else None
        cls = HTTPSConnection if is_tls else HTTPConnection
        conn = cls(parsed.hostname, port, timeout=15)
        conn.connect()
        if body:
            conn.putrequest(item["method"], path)
            for name, value in headers.items():
                conn.putheader(name, value)
            if not any(name.lower() == "content-length" for name in headers):
                conn.putheader("Content-Length", str(len(body)))
            conn.endheaders()
            if len(body) > 1:
                conn.send(body[:-1])
            barrier.wait(timeout=10)
            conn.send(body[-1:])
            sync_mode = "last_byte"
        else:
            barrier.wait(timeout=10)
            conn.request(item["method"], path, body=body, headers=headers)
            sync_mode = "preconnect"
        resp = conn.getresponse()
        data = resp.read(MAX_RESPONSE_BYTES)
        return {
            "status": resp.status,
            "sync_mode": sync_mode,
            "elapsed_ms": round((time.perf_counter() - started) * 1000),
            "sampled_body_bytes": len(data),
            "body_preview": data[:MAX_PREVIEW_BYTES].decode("utf-8", errors="replace"),
            "body_sample_truncated": len(data) == MAX_RESPONSE_BYTES,
        }
    except (HTTPException, OSError, TimeoutError, ValueError, RuntimeError) as exc:
        return {
            "error": f"{type(exc).__name__}: {exc}",
            "elapsed_ms": round((time.perf_counter() - started) * 1000),
        }
    finally:
        if conn is not None:
            conn.close()

payload_path = sys.argv[1]
try:
    with open(payload_path, "r", encoding="utf-8") as handle:
        items = json.load(handle)
finally:
    try:
        os.unlink(payload_path)
    except OSError:
        pass

barrier = Barrier(len(items))
with ThreadPoolExecutor(max_workers=len(items)) as executor:
    results = list(executor.map(lambda item: run_one(item, barrier), items))
print(json.dumps(results, ensure_ascii=False))
""".strip()


async def _run_race_in_sandbox(
    session: Any,
    requests: list[Request],
) -> list[dict[str, Any]]:
    payload = [
        {
            "url": req.full_url,
            "method": req.get_method(),
            "headers": dict(req.headers),
            "body": (
                req.data.decode("utf-8")
                if isinstance(req.data, (bytes, bytearray))
                else None
            ),
        }
        for req in requests
    ]
    payload_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    tmp_path = f"/tmp/strix_race_{uuid.uuid4().hex}.json"  # noqa: S108
    await session.write(Path(tmp_path), io.BytesIO(payload_bytes))
    result = await session.exec(
        "python3",
        "-c",
        _SANDBOX_RACE_SCRIPT,
        tmp_path,
        timeout=90,
        shell=False,
    )
    if not result.ok():
        stderr = (getattr(result, "stderr", "") or "").strip()
        raise RuntimeError(stderr or "Sandbox race execution failed.")
    stdout = (getattr(result, "stdout", "") or "").strip()
    parsed = json.loads(stdout)
    if not isinstance(parsed, list):
        raise TypeError("Sandbox race runner returned invalid JSON payload.")
    return parsed


async def _run_race(requests: list[Request]) -> list[dict[str, Any]]:
    return await asyncio.to_thread(_run_race_sync, requests)


@function_tool(timeout=60, strict_mode=False)
async def wiretools(ctx: RunContextWrapper, url: str, raw_request: str) -> str:
    r"""Send one byte-exact raw HTTP request through Caido to an in-scope target.

    Use this when a normal HTTP client would normalize the framing or headers
    under test. ``raw_request`` is Latin-1 text containing the complete wire
    bytes, including explicit ``\r\n`` sequences.
    """
    target, target_error = _prepare_raw_target(ctx, url)
    if target_error is not None:
        return _error(target_error)
    raw, raw_error = _encode_raw_request(raw_request)
    if raw_error is not None:
        return _error(raw_error)
    assert target is not None and raw is not None
    request_line = raw.split(b"\r\n", 1)[0].decode("latin-1", errors="replace")[:256]
    blocked = await check_action(
        ctx,
        "wiretools",
        {"url": _target_label(url), "request_line": request_line, "request_bytes": len(raw)},
    )
    if blocked is not None:
        return blocked

    client = await _ctx_client(ctx)
    if client is None:
        return _no_client()
    host, port, is_tls = target

    try:
        result = await _call(
            client,
            lambda c: caido_api.replay_send_raw(
                c,
                raw=raw,
                connection=ConnectionInfoInput(host=host, port=port, is_tls=is_tls),
            ),
        )
    except (BaseError, OSError, TimeoutError, RuntimeError, ValueError) as exc:
        return _err("wiretools", exc)

    response = result.get("response_raw")
    if isinstance(response, bytes):
        response_preview: str | None = response[:_MAX_RAW_REQUEST_BYTES].decode("latin-1")
        response_truncated = len(response) > _MAX_RAW_REQUEST_BYTES
    elif response is None:
        response_preview = None
        response_truncated = False
    else:
        response_text = str(response)
        response_preview = response_text[:_MAX_RAW_REQUEST_BYTES]
        response_truncated = len(response_text) > _MAX_RAW_REQUEST_BYTES
    return json.dumps(
        {
            "success": result.get("status") == "DONE" and response is not None,
            "status": result.get("status"),
            "session_id": result.get("session_id"),
            "elapsed_ms": result.get("elapsed_ms"),
            "error": result.get("error"),
            "response": response_preview,
            "response_truncated": response_truncated,
        },
        ensure_ascii=False,
        default=str,
    )


@function_tool(timeout=120, strict_mode=False)
async def race_http(  # noqa: PLR0911
    ctx: RunContextWrapper,
    raw_requests: list[Any],
    concurrency: int = 10,
) -> str:
    """Send a synchronized burst of in-scope HTTP requests for race-condition tests.

    Provide up to 32 distinct request objects. If one request is supplied, it
    is repeated ``concurrency`` times (2-32); otherwise each supplied request
    is sent once, with all requests released from the same barrier.
    """
    if not raw_requests or len(raw_requests) > _MAX_RACE_REQUESTS:
        return _error(f"raw_requests must contain 1-{_MAX_RACE_REQUESTS} requests.")
    if isinstance(concurrency, bool) or not 2 <= concurrency <= _MAX_RACE_REQUESTS:
        return _error(f"concurrency must be between 2 and {_MAX_RACE_REQUESTS}.")

    validated: list[tuple[Request, dict[str, str]]] = []
    for item in raw_requests:
        if not isinstance(item, dict):
            return _error("Each raw_requests item must be an object.")
        try:
            validated.append(_validate_race_request(ctx, item))
        except (TypeError, ValueError) as exc:
            return _error(str(exc))

    requests = (
        [validated[0][0]] * concurrency
        if len(validated) == 1
        else [request for request, _ in validated]
    )
    blocked = await check_action(
        ctx,
        "race_http",
        {
            "requests": [summary for _, summary in validated],
            "send_count": len(requests),
            "concurrency": len(requests),
        },
    )
    if blocked is not None:
        return blocked

    session = (
        ctx.context.get("sandbox_session")
        if isinstance(ctx.context, dict)
        else None
    )
    if session is None:
        return _error(
            "No sandbox session available; refusing to run race_http from the host."
        )

    try:
        results = await _run_race_in_sandbox(session, requests)
    except (OSError, TimeoutError, RuntimeError, TypeError, ValueError) as exc:
        return _error(f"race_http failed in sandbox: {exc}")
    return json.dumps(
        {
            "success": all("error" not in result for result in results),
            "send_count": len(results),
            "execution_scope": "sandbox",
            "results": results,
        },
        ensure_ascii=False,
    )
