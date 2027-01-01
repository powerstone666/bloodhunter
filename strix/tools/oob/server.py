"""Opt-in, run-scoped passive OOB HTTP + DNS callback listener and probe registry."""

from __future__ import annotations

import logging
import os
import re
import secrets
import socket
import socketserver
import struct
import threading
from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit


logger = logging.getLogger(__name__)

OOB_REGISTRY_CONTEXT_KEY = "oob_registry"

ENV_OOB_MODE = "STRIX_OOB_MODE"
ENV_OOB_HTTP_ADDR = "STRIX_OOB_HTTP_ADDR"
ENV_OOB_PUBLIC_BASE_URL = "STRIX_OOB_PUBLIC_BASE_URL"
ENV_OOB_DNS_ADDR = "STRIX_OOB_DNS_ADDR"
ENV_OOB_DNS_DOMAIN = "STRIX_OOB_DNS_DOMAIN"

_TOKEN_PREFIX = "oob_"  # noqa: S105
_TOKEN_RE = re.compile(r"(oob_[0-9a-f]{32})")
_MAX_PROBES = 1024
_MAX_INTERACTIONS = 256
_MAX_PATH_CHARS = 256
_MAX_METHOD_CHARS = 16
_MAX_UA_CHARS = 256

_DNS_QTYPE_NAMES = {
    1: "A",
    2: "NS",
    5: "CNAME",
    6: "SOA",
    12: "PTR",
    15: "MX",
    16: "TXT",
    28: "AAAA",
    33: "SRV",
    255: "ANY",
}


def _truncate(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    return value[:limit]


def _normalize_public_base_url(raw: str) -> str:
    cleaned = raw.strip()
    parsed = urlsplit(cleaned)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or parsed.username
        or parsed.password
    ):
        raise ValueError(f"{ENV_OOB_PUBLIC_BASE_URL} must be an http(s) URL without userinfo")
    if parsed.query or parsed.fragment:
        raise ValueError(f"{ENV_OOB_PUBLIC_BASE_URL} must not contain a query or fragment")
    return cleaned.rstrip("/")


def _parse_dns_question(packet: bytes) -> tuple[str, int, int] | None:
    """Parse (qname, qtype, question_end_offset) from a standard DNS query packet."""
    if len(packet) < 12:
        return None
    qdcount = struct.unpack("!H", packet[4:6])[0]
    if qdcount < 1:
        return None
    offset = 12
    labels: list[str] = []
    while offset < len(packet):
        length = packet[offset]
        offset += 1
        if length == 0:
            break
        if length & 0xC0 or offset + length > len(packet):
            return None
        labels.append(packet[offset : offset + length].decode("ascii", errors="replace"))
        offset += length
    if offset + 4 > len(packet):
        return None
    qtype, _qclass = struct.unpack("!HH", packet[offset : offset + 4])
    return ".".join(labels).lower(), qtype, offset + 4


def _build_dns_response(query: bytes, qtype: int, question_end: int) -> bytes:
    """Build a minimal RFC 1035 NOERROR response (127.0.0.1 for A queries)."""
    tx_id = query[:2]
    question = query[12:question_end]
    if qtype == 1:
        # QR=1, RD=copy, RA=1 -> 0x8180; QDCOUNT=1, ANCOUNT=1
        header = tx_id + struct.pack("!HHHHH", 0x8180, 1, 1, 0, 0)
        answer = struct.pack("!HHHIH", 0xC00C, 1, 1, 60, 4) + socket.inet_aton("127.0.0.1")
        return header + question + answer
    header = tx_id + struct.pack("!HHHHH", 0x8180, 1, 0, 0, 0)
    return header + question


@dataclass(frozen=True, slots=True)
class OobConfig:
    """Explicit opt-in configuration for passive OOB HTTP and/or DNS listeners."""

    addr: str | None = None
    public_base_url: str | None = None
    dns_addr: str | None = None
    dns_domain: str | None = None

    @classmethod
    def from_env(cls) -> OobConfig | None:
        """Load OOB config from environment variables, or return ``None`` if disabled."""
        mode = os.environ.get(ENV_OOB_MODE, "").strip().lower()
        if mode in {"off", "disabled", "false", "0"}:
            return None
        if mode not in {"", "on", "enabled", "true", "1"}:
            raise ValueError(f"Unsupported {ENV_OOB_MODE} value: {mode!r}")

        addr = os.environ.get(ENV_OOB_HTTP_ADDR, "").strip() or None
        base = os.environ.get(ENV_OOB_PUBLIC_BASE_URL, "").strip() or None
        dns_addr = os.environ.get(ENV_OOB_DNS_ADDR, "").strip() or None
        dns_domain = os.environ.get(ENV_OOB_DNS_DOMAIN, "").strip().strip(".").lower() or None

        http_enabled = bool(addr and base)
        dns_enabled = bool(dns_addr and dns_domain)
        if not http_enabled and not dns_enabled:
            return None

        normalized_base = _normalize_public_base_url(base) if http_enabled and base else None
        return cls(
            addr=addr if http_enabled else None,
            public_base_url=normalized_base,
            dns_addr=dns_addr if dns_enabled else None,
            dns_domain=dns_domain if dns_enabled else None,
        )


@dataclass(slots=True)
class OobProbe:
    """One allocated OOB callback token and its metadata."""

    token: str
    label: str
    callback_url: str | None
    callback_dns: str | None
    created_at: str
    origin_url: str | None = None
    origin_method: str | None = None
    hit_count: int = 0


@dataclass(frozen=True, slots=True)
class OobInteraction:
    """One recorded passive HTTP or DNS callback correlated to an allocated probe."""

    id: str
    token: str
    label: str
    protocol: str
    method: str
    path: str
    remote_ip: str
    user_agent: str
    query_keys: list[str] = field(default_factory=list)
    received_at: str = ""


class _ThreadedUDPServer(socketserver.ThreadingMixIn, socketserver.UDPServer):
    allow_reuse_address = True
    daemon_threads = True


class OobRegistry:
    """Run-scoped passive OOB probe allocator and HTTP/DNS callback listeners."""

    def __init__(self, config: OobConfig) -> None:
        self._config = config
        self._lock = threading.RLock()
        self._probes: dict[str, OobProbe] = {}
        self._interactions: deque[OobInteraction] = deque(maxlen=_MAX_INTERACTIONS)
        self._http_server: ThreadingHTTPServer | None = None
        self._http_thread: threading.Thread | None = None
        self._bound_port: int | None = None
        self._dns_server: _ThreadedUDPServer | None = None
        self._dns_thread: threading.Thread | None = None
        self._bound_dns_port: int | None = None

    @property
    def bound_port(self) -> int | None:
        return self._bound_port

    @property
    def bound_dns_port(self) -> int | None:
        return self._bound_dns_port

    def start(self) -> None:
        """Start configured passive HTTP and/or DNS callback listeners."""
        if self._config.addr and self._http_server is None:
            self._start_http(self._config.addr)
        if self._config.dns_addr and self._dns_server is None:
            self._start_dns(self._config.dns_addr)

    def _start_http(self, addr: str) -> None:
        host, _, port_str = addr.rpartition(":")
        if not host:
            host = "127.0.0.1"
        port = int(port_str) if port_str else 0

        registry = self

        class _OobHandler(BaseHTTPRequestHandler):
            def _handle(self) -> None:
                registry._record_http_request(
                    method=self.command or "GET",
                    raw_path=self.path or "/",
                    remote_ip=self.client_address[0] if self.client_address else "",
                    user_agent=self.headers.get("User-Agent", ""),
                )
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", "3")
                self.end_headers()
                self.wfile.write(b"ok\n")

            def do_GET(self) -> None:
                self._handle()

            def do_POST(self) -> None:
                self._handle()

            def do_PUT(self) -> None:
                self._handle()

            def do_DELETE(self) -> None:
                self._handle()

            def do_HEAD(self) -> None:
                self._handle()

            def do_OPTIONS(self) -> None:
                self._handle()

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002, ARG002
                return

        server = ThreadingHTTPServer((host, port), _OobHandler)
        self._bound_port = server.server_address[1]
        self._http_server = server
        self._http_thread = threading.Thread(
            target=server.serve_forever, name="strix-oob-http", daemon=True
        )
        self._http_thread.start()
        logger.info("OOB passive HTTP listener started on %s:%s", host, self._bound_port)

    def _start_dns(self, addr: str) -> None:
        host, _, port_str = addr.rpartition(":")
        if not host:
            host = "127.0.0.1"
        port = int(port_str) if port_str else 0

        registry = self

        class _DnsHandler(socketserver.BaseRequestHandler):
            def handle(self) -> None:
                packet, sock = self.request
                parsed = _parse_dns_question(packet)
                if parsed is None:
                    return
                qname, qtype, question_end = parsed
                registry._record_dns_query(
                    qname=qname,
                    qtype=qtype,
                    remote_ip=self.client_address[0] if self.client_address else "",
                )
                sock.sendto(_build_dns_response(packet, qtype, question_end), self.client_address)

        server = _ThreadedUDPServer((host, port), _DnsHandler)
        self._bound_dns_port = server.server_address[1]
        self._dns_server = server
        self._dns_thread = threading.Thread(
            target=server.serve_forever, name="strix-oob-dns", daemon=True
        )
        self._dns_thread.start()
        logger.info("OOB passive DNS listener started on %s:%s", host, self._bound_dns_port)

    def close(self) -> None:
        """Stop all running OOB listeners."""
        http_server = self._http_server
        self._http_server = None
        if http_server is not None:
            http_server.shutdown()
            http_server.server_close()
        if self._http_thread is not None:
            self._http_thread.join(timeout=2.0)
            self._http_thread = None

        dns_server = self._dns_server
        self._dns_server = None
        if dns_server is not None:
            dns_server.shutdown()
            dns_server.server_close()
        if self._dns_thread is not None:
            self._dns_thread.join(timeout=2.0)
            self._dns_thread = None

    def _effective_base_url(self) -> str | None:
        base = self._config.public_base_url
        if not base:
            return None
        if self._bound_port is not None and ":0" in base:
            return base.replace(":0", f":{self._bound_port}", 1)
        return base

    def allocate_probe(
        self,
        label: str,
        *,
        origin_url: str | None = None,
        origin_method: str | None = None,
    ) -> OobProbe:
        """Allocate a new run-scoped OOB callback token and URL/hostname."""
        cleaned_label = _truncate(label.strip() or "probe", 128)
        with self._lock:
            if len(self._probes) >= _MAX_PROBES:
                raise RuntimeError(f"OOB probe limit reached ({_MAX_PROBES})")
            token = f"{_TOKEN_PREFIX}{secrets.token_hex(16)}"
            base_url = self._effective_base_url()
            callback_url = f"{base_url}/{token}" if base_url else None
            callback_dns = (
                f"{token}.{self._config.dns_domain}" if self._config.dns_domain else None
            )
            probe = OobProbe(
                token=token,
                label=cleaned_label,
                callback_url=callback_url,
                callback_dns=callback_dns,
                created_at=datetime.now(UTC).isoformat(),
                origin_url=_truncate(origin_url.strip(), 512) if origin_url else None,
                origin_method=_truncate(origin_method.strip().upper(), 16)
                if origin_method
                else None,
            )
            self._probes[token] = probe
            return probe

    def _record_http_request(
        self,
        *,
        method: str,
        raw_path: str,
        remote_ip: str,
        user_agent: str,
    ) -> None:
        parsed = urlsplit(raw_path)
        match = _TOKEN_RE.search(parsed.path)
        if not match:
            return
        token = match.group(1)
        with self._lock:
            probe = self._probes.get(token)
            if probe is None:
                return
            probe.hit_count += 1
            query_keys = sorted(parse_qs(parsed.query, keep_blank_values=True).keys())[:32]
            self._interactions.append(
                OobInteraction(
                    id=f"int_{secrets.token_hex(8)}",
                    token=token,
                    label=probe.label,
                    protocol="http",
                    method=_truncate(method.upper(), _MAX_METHOD_CHARS),
                    path=_truncate(parsed.path, _MAX_PATH_CHARS),
                    remote_ip=_truncate(remote_ip, 64),
                    user_agent=_truncate(user_agent, _MAX_UA_CHARS),
                    query_keys=query_keys,
                    received_at=datetime.now(UTC).isoformat(),
                )
            )

    def _record_dns_query(self, *, qname: str, qtype: int, remote_ip: str) -> None:
        match = _TOKEN_RE.search(qname)
        if not match:
            return
        token = match.group(1)
        with self._lock:
            probe = self._probes.get(token)
            if probe is None:
                return
            probe.hit_count += 1
            qtype_name = _DNS_QTYPE_NAMES.get(qtype, f"TYPE{qtype}")
            self._interactions.append(
                OobInteraction(
                    id=f"int_{secrets.token_hex(8)}",
                    token=token,
                    label=probe.label,
                    protocol="dns",
                    method=qtype_name,
                    path=_truncate(qname, _MAX_PATH_CHARS),
                    remote_ip=_truncate(remote_ip, 64),
                    user_agent="",
                    query_keys=[],
                    received_at=datetime.now(UTC).isoformat(),
                )
            )

    def poll_interactions(
        self, *, token: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        """Return recorded interactions, newest first, optionally filtered by token."""
        bounded_limit = max(1, min(limit, _MAX_INTERACTIONS))
        with self._lock:
            items = list(reversed(self._interactions))
            if token:
                items = [item for item in items if item.token == token.strip()]
            return [asdict(item) for item in items[:bounded_limit]]

    def list_probes(self) -> list[dict[str, Any]]:
        """Return all allocated probes for this run."""
        with self._lock:
            return [asdict(probe) for probe in self._probes.values()]
