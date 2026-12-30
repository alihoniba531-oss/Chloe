"""SSRF-hardened Streamable HTTP MCP client (HTTPS:443, pinned IP, no redirects, 1MB cap)."""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
import ipaddress
import itertools
import json
import math
import re
import socket
import ssl
from threading import Lock, Timer
import time
import unicodedata
from urllib.parse import urlsplit

import httpcore
import httpx

MAX_RESPONSE_BYTES = 1_000_000
MAX_REQUEST_BYTES = 65_536
MAX_URL_LENGTH = 512
MAX_PATH_LENGTH = 256
MAX_SSE_EVENTS = 256
MAX_JSON_DEPTH = 32
MAX_LIST_PAGES = 10
MAX_TOOLS_PER_SERVER = 50
DEFAULT_TIMEOUT_SECONDS = 8.0
_DNS_TIMEOUT = 5.0
_DNS_POOL = ThreadPoolExecutor(max_workers=16, thread_name_prefix="chloe-ext-mcp-dns")
_REQUEST_IDS = itertools.count(1)

_NAT64_WELL_KNOWN = ipaddress.ip_network("64:ff9b::/96")
_NAT64_LOCAL = ipaddress.ip_network("64:ff9b:1::/48")
_SIX_TO_FOUR = ipaddress.ip_network("2002::/16")
_TEREDO = ipaddress.ip_network("2001::/32")
_SPECIAL_V4 = (
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.0.0.0/24"),
    ipaddress.ip_network("192.0.2.0/24"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("198.18.0.0/15"),
    ipaddress.ip_network("198.51.100.0/24"),
    ipaddress.ip_network("203.0.113.0/24"),
    ipaddress.ip_network("224.0.0.0/4"),
    ipaddress.ip_network("240.0.0.0/4"),
)
_FORBIDDEN_SUFFIXES = (
    ".localhost", ".local", ".internal", ".lan", ".home.arpa", ".test",
    ".invalid", ".example", ".onion", ".alt", ".arpa", ".corp", ".home", ".intranet",
)
_FORBIDDEN_CUSTOM_HEADERS = frozenset({
    "host", "content-length", "transfer-encoding", "connection", "cookie",
    "proxy-authorization", "forwarded", "authorization", "content-type", "accept",
    "accept-encoding", "mcp-session-id", "keep-alive", "upgrade", "te", "trailer",
})
_HEADER_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9-]{0,63}$")
_SESSION_ID_RE = re.compile(r"^[\x21-\x7e]{1,256}$")
_SUPPORTED_PROTOCOLS = frozenset({"2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"})
_DEFAULT_PROTOCOL = "2025-03-26"


class UnsafeMcpUrlError(ValueError):
    """MCP endpoint URL failed strict HTTPS:443 public-address checks."""

    def __init__(self, code: str = "unsafe_url"):
        super().__init__("须为可公网访问的 HTTPS 地址（仅限 443 端口）")
        self.code = code


def clamp_timeout_seconds(value) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return DEFAULT_TIMEOUT_SECONDS
    fval = float(value)
    if not math.isfinite(fval) or not (1.0 <= fval <= 30.0):
        return DEFAULT_TIMEOUT_SECONDS
    return fval


def validate_auth_header_name(name: str | None) -> str | None:
    if name is None:
        return None
    if not isinstance(name, str) or not _HEADER_NAME_RE.fullmatch(name):
        raise ValueError("invalid_auth_header")
    low = name.lower()
    if low in _FORBIDDEN_CUSTOM_HEADERS or low.startswith("x-forwarded-"):
        raise ValueError("forbidden_auth_header")
    return name


def _is_numeric_or_abbrev_host(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    parts = host.split(".")
    if all(p.isdigit() for p in parts):
        return True
    if parts and all(re.fullmatch(r"(?:0[xX][0-9a-fA-F]+|0[0-7]*|[0-9]+)", p) for p in parts):
        return True
    return False


def normalize_mcp_endpoint_url(raw) -> str:
    if (
        not isinstance(raw, str)
        or not raw
        or len(raw) > MAX_URL_LENGTH
        or any(c.isspace() or unicodedata.category(c) == "Cc" or c == "\\" for c in raw)
    ):
        raise UnsafeMcpUrlError()
    if "?" in raw or "#" in raw:
        raise UnsafeMcpUrlError()
    try:
        parts = urlsplit(raw)
        port = parts.port
        raw_host = parts.hostname or ""
        host = raw_host.encode("idna").decode("ascii").lower().rstrip(".")
    except (ValueError, UnicodeError):
        raise UnsafeMcpUrlError() from None
    if (
        parts.scheme.lower() != "https"
        or not host
        or parts.username is not None
        or parts.password is not None
        or port not in {None, 443}
    ):
        raise UnsafeMcpUrlError()
    if not parts.scheme.isascii() or not parts.path.isascii():
        raise UnsafeMcpUrlError()
    if parts.netloc.endswith(":") or ":" in host or len(host) > 253 or "." not in host:
        raise UnsafeMcpUrlError()
    if not re.fullmatch(r"[a-z0-9.-]+", host):
        raise UnsafeMcpUrlError()
    if any(not lbl or len(lbl) > 63 or lbl.startswith("-") or lbl.endswith("-") for lbl in host.split(".")):
        raise UnsafeMcpUrlError()
    if _is_numeric_or_abbrev_host(host):
        raise UnsafeMcpUrlError()
    if any(host == suf.lstrip(".") or host.endswith(suf) for suf in _FORBIDDEN_SUFFIXES):
        raise UnsafeMcpUrlError()
    path = parts.path or "/"
    if len(path) > MAX_PATH_LENGTH or ".." in path or "//" in path:
        raise UnsafeMcpUrlError()
    if not re.fullmatch(r"/[A-Za-z0-9._~/-]*", path):
        raise UnsafeMcpUrlError()
    return f"https://{host}{path}"


def is_public_global_ip(raw_ip: str) -> bool:
    try:
        ip = ipaddress.ip_address(raw_ip)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return is_public_global_ip(str(ip.ipv4_mapped))
        if ip in _NAT64_WELL_KNOWN or ip in _NAT64_LOCAL:
            return is_public_global_ip(str(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)))
        if ip in _SIX_TO_FOUR:
            return is_public_global_ip(str(ip.sixtofour)) if ip.sixtofour else False
        if ip in _TEREDO:
            return False
        if ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            return False
        return bool(ip.is_global)
    if any(ip in net for net in _SPECIAL_V4):
        return False
    return bool(ip.is_global and not ip.is_multicast)


def resolve_public_ips(hostname: str, port: int = 443, *, timeout: float | None = None) -> tuple[str, ...]:
    budget = _DNS_TIMEOUT if timeout is None else max(0.2, min(_DNS_TIMEOUT, float(timeout)))
    future = _DNS_POOL.submit(socket.getaddrinfo, hostname, port, type=socket.SOCK_STREAM)
    try:
        records = future.result(timeout=budget)
    except FutureTimeoutError:
        raise UnsafeMcpUrlError("timeout") from None
    except OSError:
        raise UnsafeMcpUrlError("dns_failed") from None
    if not records:
        raise UnsafeMcpUrlError("dns_empty")
    ips: list[str] = []
    for rec in records:
        sockaddr = rec[4]
        if not sockaddr:
            raise UnsafeMcpUrlError("dns_bad")
        candidate = str(sockaddr[0])
        if not is_public_global_ip(candidate):
            raise UnsafeMcpUrlError("ssrf_blocked")
        if candidate not in ips:
            ips.append(candidate)
    if not ips:
        raise UnsafeMcpUrlError("dns_empty")
    return tuple(ips)


class _TrackedStream(httpcore.NetworkStream):
    def __init__(self, stream: httpcore.NetworkStream, backend: "McpPinnedBackend", counter: list[int] | None = None):
        self.stream = stream
        self.backend = backend
        self.counter = counter if counter is not None else [0]
        backend.record_stream(self)

    def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        data = self.stream.read(max_bytes, timeout)
        self.counter[0] += len(data)
        if self.counter[0] > MAX_RESPONSE_BYTES + 4096:
            self.backend.abort()
            raise httpcore.ReadError("too_large")
        return data

    def write(self, buffer: bytes, timeout: float | None = None) -> None:
        self.stream.write(buffer, timeout)

    def close(self) -> None:
        self.stream.close()

    def start_tls(self, ssl_context, server_hostname: str | None = None, timeout: float | None = None):
        wrapped = self.stream.start_tls(ssl_context, server_hostname=server_hostname, timeout=timeout)
        return _TrackedStream(wrapped, self.backend, self.counter)

    def get_extra_info(self, info: str):
        return self.stream.get_extra_info(info)


class McpPinnedBackend(httpcore.NetworkBackend):
    def __init__(self, network_backend: httpcore.NetworkBackend | None = None):
        self.network_backend = network_backend if network_backend is not None else httpcore.SyncBackend()
        self.streams: list[_TrackedStream] = []
        self.sockets: list = []
        self.lock = Lock()
        self.aborted = False

    def record_stream(self, stream: _TrackedStream) -> None:
        sock = stream.get_extra_info("socket")
        with self.lock:
            self.streams.append(stream)
            if sock is not None:
                self.sockets.append(sock)
            aborted = self.aborted
        if aborted:
            self.abort()

    def connect_tcp(self, host: str, port: int, timeout: float | None = None, local_address: str | None = None, socket_options=None):
        if port != 443:
            raise UnsafeMcpUrlError()
        normalize_mcp_endpoint_url(f"https://{host}")
        if self.aborted:
            raise httpcore.ConnectTimeout()
        ips = resolve_public_ips(host, port, timeout=timeout)
        stream = self.network_backend.connect_tcp(
            ips[0], port, timeout=timeout, local_address=local_address, socket_options=socket_options,
        )
        return _TrackedStream(stream, self)

    def connect_unix_socket(self, *args, **kwargs):
        raise UnsafeMcpUrlError()

    def sleep(self, seconds: float) -> None:
        self.network_backend.sleep(seconds)

    def abort(self) -> None:
        with self.lock:
            self.aborted = True
            sockets = list(self.sockets)
        for sock in sockets:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


from contextlib import contextmanager


@contextmanager
def _map_mcp_core_errors():
    try:
        yield
    except UnsafeMcpUrlError as exc:
        raise httpx.ConnectError(exc.code) from None
    except httpcore.TimeoutException:
        raise httpx.ReadTimeout("timeout") from None
    except httpcore.ReadError as exc:
        msg = "too_large" if "too_large" in str(exc) else "network_error"
        raise httpx.ReadError(msg) from None
    except httpcore.NetworkError:
        raise httpx.ConnectError("network_error") from None
    except httpcore.ProtocolError:
        raise httpx.ProtocolError("bad_response") from None


class _McpResponseStream(httpx.SyncByteStream):
    def __init__(self, stream):
        self._stream = stream

    def __iter__(self):
        with _map_mcp_core_errors():
            yield from self._stream

    def close(self) -> None:
        with _map_mcp_core_errors():
            self._stream.close()


class McpPinnedTransport(httpx.BaseTransport):
    def __init__(self, endpoint_url: str, *, network_backend: httpcore.NetworkBackend | None = None):
        self.endpoint_url = normalize_mcp_endpoint_url(endpoint_url)
        self.hostname = urlsplit(self.endpoint_url).hostname or ""
        self.backend = McpPinnedBackend(network_backend)
        self.pool = httpcore.ConnectionPool(
            network_backend=self.backend,
            ssl_context=ssl.create_default_context(),
            http1=True,
            http2=False,
            retries=0,
        )

    def abort(self) -> None:
        self.backend.abort()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        raw_host = request.url.raw_host.decode("ascii").lower()
        if request.url.scheme != "https" or raw_host != self.hostname.lower() or request.url.port not in {None, 443}:
            raise httpx.ConnectError("ssrf_blocked")
        headers = list(request.headers.raw)
        core_req = httpcore.Request(
            method=request.method.encode("ascii"),
            url=httpcore.URL(scheme=b"https", host=raw_host.encode("ascii"), port=443, target=request.url.raw_path),
            headers=headers,
            content=request.content,
            extensions={**request.extensions, "sni_hostname": raw_host},
        )
        with _map_mcp_core_errors():
            core_resp = self.pool.handle_request(core_req)
        return httpx.Response(
            status_code=core_resp.status,
            headers=core_resp.headers,
            stream=_McpResponseStream(core_resp.stream),
            extensions=core_resp.extensions,
        )

    def close(self) -> None:
        self.abort()
        self.pool.close()


def _check_json_depth(obj, depth: int = 0) -> bool:
    if depth > MAX_JSON_DEPTH:
        return False
    if isinstance(obj, dict):
        return len(obj) <= 2000 and all(_check_json_depth(v, depth + 1) for v in obj.values())
    if isinstance(obj, list):
        return len(obj) <= 5000 and all(_check_json_depth(v, depth + 1) for v in obj)
    return True


def _strict_json_loads(text: str):
    def _no_const(_val):
        raise ValueError("non_finite_json")

    data = json.loads(text, parse_constant=_no_const)
    if not _check_json_depth(data):
        raise ValueError("json_too_deep")
    return data


def _sse_events(text: str):
    data: list[str] = []
    event_name = ""
    count = 0
    for line in [*re.split(r"\r\n|\r|\n", text), ""]:
        if not line:
            if data:
                count += 1
                if count > MAX_SSE_EVENTS:
                    raise ValueError("sse_too_many_events")
                if event_name in ("", "message"):
                    yield "\n".join(data)
            data = []
            event_name = ""
        elif not line.startswith(":"):
            field, _, value = line.partition(":")
            val = value[1:] if value.startswith(" ") else value
            if field == "data":
                data.append(val)
            elif field == "event":
                event_name = val.strip()


def _parse_rpc_message(raw: bytes, content_type: str, request_id: int) -> tuple[dict | None, str]:
    ctype = (content_type or "").split(";", 1)[0].strip().lower()
    if ctype not in ("application/json", "text/event-stream"):
        return None, "bad_content_type"
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return None, "bad_response"

    candidates = []
    try:
        if ctype == "text/event-stream":
            for payload in _sse_events(text):
                msg = _strict_json_loads(payload)
                if isinstance(msg, dict) and msg.get("jsonrpc") == "2.0" and type(msg.get("id")) is int and msg.get("id") == request_id:
                    candidates.append(msg)
                    break
        else:
            msg = _strict_json_loads(text)
            if isinstance(msg, dict):
                candidates.append(msg)
    except ValueError as exc:
        return None, "too_large" if str(exc) == "sse_too_many_events" else "bad_response"

    if not candidates:
        return None, "bad_response"
    msg = candidates[0]
    if msg.get("jsonrpc") != "2.0" or type(msg.get("id")) is not int or msg.get("id") != request_id:
        return None, "bad_response"
    has_res = "result" in msg
    has_err = "error" in msg
    if has_res == has_err:
        return None, "bad_response"
    if has_err:
        return None, "rpc_error"
    if not isinstance(msg.get("result"), dict):
        return None, "bad_response"
    return msg["result"], ""


def _build_headers(auth_type: str, auth_header_name: str | None, credential: str | None, session_id: str | None) -> dict[str, str]:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "Accept-Encoding": "identity",
    }
    if credential and auth_type == "bearer":
        if any(c in credential for c in ("\r", "\n")):
            raise ValueError("bad_credential")
        headers["Authorization"] = f"Bearer {credential}"
    elif credential and auth_type == "api_key_header":
        hdr = validate_auth_header_name(auth_header_name)
        if not hdr or any(c in credential for c in ("\r", "\n")):
            raise ValueError("bad_credential")
        headers[hdr] = credential
    if session_id and _SESSION_ID_RE.fullmatch(session_id):
        headers["Mcp-Session-Id"] = session_id
    return headers


def _post_rpc_sync(
    endpoint_url: str,
    method: str,
    params: dict | None,
    *,
    auth_type: str = "none",
    auth_header_name: str | None = None,
    credential: str | None = None,
    session_id: str | None = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    is_notification: bool = False,
    transport: httpx.BaseTransport | None = None,
) -> dict:
    started = time.monotonic()
    budget = clamp_timeout_seconds(timeout_seconds)
    try:
        clean_url = normalize_mcp_endpoint_url(endpoint_url)
    except UnsafeMcpUrlError as exc:
        return {"ok": False, "error": exc.code}

    req_id = None if is_notification else next(_REQUEST_IDS)
    payload: dict = {"jsonrpc": "2.0", "method": method}
    if req_id is not None:
        payload["id"] = req_id
    if params is not None:
        payload["params"] = params
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if len(body) > MAX_REQUEST_BYTES:
        return {"ok": False, "error": "request_too_large"}

    try:
        headers = _build_headers(auth_type, auth_header_name, credential, session_id)
    except ValueError:
        return {"ok": False, "error": "bad_auth_config"}

    owned_transport = transport is None
    active_transport = McpPinnedTransport(clean_url) if owned_transport else transport
    timer: Timer | None = None

    def _on_timeout():
        if hasattr(active_transport, "abort"):
            active_transport.abort()

    try:
        remaining = budget - (time.monotonic() - started)
        if remaining <= 0:
            return {"ok": False, "error": "timeout"}
        timer = Timer(remaining, _on_timeout)
        timer.daemon = True
        timer.start()

        with httpx.Client(
            transport=active_transport,
            follow_redirects=False,
            trust_env=False,
            timeout=httpx.Timeout(remaining),
        ) as client:
            with client.stream("POST", clean_url, content=body, headers=headers) as resp:
                status = resp.status_code
                if status in (301, 302, 303, 307, 308):
                    return {"ok": False, "error": "redirect_blocked"}
                if status in (401, 403):
                    return {"ok": False, "error": "auth_failed"}
                if status == 404:
                    return {"ok": False, "error": "session_not_found"}
                if status == 429:
                    return {"ok": False, "error": "rate_limit"}
                if status >= 500:
                    return {"ok": False, "error": "http_5xx"}
                if is_notification and status in (200, 202, 204):
                    return {"ok": True, "result": {}, "session_id": None}
                if status != 200:
                    return {"ok": False, "error": "http_error"}

                enc = (resp.headers.get("content-encoding") or "").strip().lower()
                if enc and enc != "identity":
                    return {"ok": False, "error": "bad_encoding"}
                cl = resp.headers.get("content-length")
                if cl is not None:
                    try:
                        if int(cl) > MAX_RESPONSE_BYTES:
                            return {"ok": False, "error": "too_large"}
                    except ValueError:
                        return {"ok": False, "error": "bad_response"}

                ctype = resp.headers.get("content-type") or ""
                is_sse = ctype.split(";", 1)[0].strip().lower() == "text/event-stream"
                chunks: list[bytes] = []
                total = 0
                sse_pending = bytearray()
                sse_events_seen = 0
                for chunk in resp.iter_bytes():
                    if time.monotonic() - started > budget:
                        return {"ok": False, "error": "timeout"}
                    total += len(chunk)
                    if total > MAX_RESPONSE_BYTES:
                        return {"ok": False, "error": "too_large"}
                    if is_sse and req_id is not None:
                        sse_pending.extend(chunk)
                        while True:
                            pos_lf = sse_pending.find(b"\n\n")
                            pos_crlf = sse_pending.find(b"\r\n\r\n")
                            if pos_lf == -1 and pos_crlf == -1:
                                break
                            if pos_crlf != -1 and (pos_lf == -1 or pos_crlf < pos_lf):
                                block = bytes(sse_pending[:pos_crlf])
                                del sse_pending[:pos_crlf + 4]
                            else:
                                block = bytes(sse_pending[:pos_lf])
                                del sse_pending[:pos_lf + 2]
                            sse_events_seen += 1
                            if sse_events_seen > MAX_SSE_EVENTS:
                                return {"ok": False, "error": "too_large"}
                            data_lines: list[bytes] = []
                            event_name = b""
                            for raw_ln in block.replace(b"\r\n", b"\n").replace(b"\r", b"\n").split(b"\n"):
                                if not raw_ln or raw_ln.startswith(b":"):
                                    continue
                                field, sep, val = raw_ln.partition(b":")
                                if not sep:
                                    continue
                                if val.startswith(b" "):
                                    val = val[1:]
                                if field == b"data":
                                    data_lines.append(val)
                                elif field == b"event":
                                    event_name = val.strip()
                            if not data_lines or event_name not in (b"", b"message"):
                                continue
                            payload = b"\n".join(data_lines)
                            try:
                                parsed_ev = _strict_json_loads(payload.decode("utf-8", errors="strict"))
                            except (UnicodeDecodeError, ValueError):
                                return {"ok": False, "error": "bad_response"}
                            if isinstance(parsed_ev, dict) and parsed_ev.get("jsonrpc") == "2.0" and type(parsed_ev.get("id")) is int and parsed_ev.get("id") == req_id:
                                raw_sid = resp.headers.get("mcp-session-id")
                                valid_sid = raw_sid if (raw_sid and _SESSION_ID_RE.fullmatch(raw_sid)) else None
                                has_res = "result" in parsed_ev
                                has_err = "error" in parsed_ev
                                if has_res == has_err:
                                    return {"ok": False, "error": "bad_response"}
                                if has_err:
                                    return {"ok": False, "error": "rpc_error"}
                                if not isinstance(parsed_ev.get("result"), dict):
                                    return {"ok": False, "error": "bad_response"}
                                return {"ok": True, "result": parsed_ev["result"], "session_id": valid_sid}
                    else:
                        chunks.append(chunk)

                raw = bytes(sse_pending) if (is_sse and req_id is not None) else b"".join(chunks)
                raw_sid = resp.headers.get("mcp-session-id")
                valid_sid = raw_sid if (raw_sid and _SESSION_ID_RE.fullmatch(raw_sid)) else None

        if req_id is None:
            return {"ok": True, "result": {}, "session_id": valid_sid}
        result, err = _parse_rpc_message(raw, ctype, req_id)
        if err:
            return {"ok": False, "error": err}
        return {"ok": True, "result": result, "session_id": valid_sid}
    except httpx.TimeoutException:
        return {"ok": False, "error": "timeout"}
    except httpx.ConnectError as exc:
        msg = str(exc)
        if msg in ("ssrf_blocked", "unsafe_url", "timeout", "dns_failed", "dns_empty", "dns_bad"):
            return {"ok": False, "error": msg}
        return {"ok": False, "error": "network_error"}
    except httpx.HTTPError as exc:
        msg = str(exc)
        if msg in ("too_large", "ssrf_blocked", "network_error", "timeout", "bad_response"):
            return {"ok": False, "error": msg}
        return {"ok": False, "error": "bad_response"}
    except Exception:
        return {"ok": False, "error": "exception"}
    finally:
        if timer is not None:
            timer.cancel()
        if owned_transport and hasattr(active_transport, "close"):
            try:
                active_transport.close()
            except Exception:
                pass


def _extract_tool_text(result: dict) -> tuple[str, bool, bool]:
    """Return (joined_text, is_error, is_quota)."""
    content = result.get("content")
    texts: list[str] = []
    if isinstance(content, list):
        for block in content:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "text" and isinstance(block.get("text"), str):
                texts.append(block["text"])
            elif btype in ("image", "audio", "resource"):
                texts.append("[已忽略非文本附件]")
    joined = "\n".join(texts)
    is_err = result.get("isError") is True
    is_quota = is_err and ("OVER_LIMIT" in joined or "RATE_LIMIT" in joined)
    return joined, is_err, is_quota


async def initialize_session(endpoint_url: str, **kwargs) -> dict:
    params = {
        "protocolVersion": _DEFAULT_PROTOCOL,
        "capabilities": {},
        "clientInfo": {"name": "chloe", "version": "1"},
    }
    resp = await asyncio.to_thread(_post_rpc_sync, endpoint_url, "initialize", params, **kwargs)
    if not resp.get("ok"):
        return resp
    result = resp.get("result") or {}
    proto = result.get("protocolVersion")
    if proto not in _SUPPORTED_PROTOCOLS:
        return {"ok": False, "error": "unsupported_protocol"}
    caps = result.get("capabilities")
    if not isinstance(caps, dict) or "tools" not in caps:
        return {"ok": False, "error": "tools_capability_missing"}
    sid = resp.get("session_id")
    notify_kwargs = {**kwargs, "session_id": sid, "is_notification": True}
    await asyncio.to_thread(_post_rpc_sync, endpoint_url, "notifications/initialized", None, **notify_kwargs)
    info = result.get("serverInfo") if isinstance(result.get("serverInfo"), dict) else {}
    return {
        "ok": True,
        "protocol_version": proto,
        "session_id": sid,
        "server_name": str(info.get("name") or "")[:64],
    }


async def list_tools(endpoint_url: str, **kwargs) -> dict:
    tools: list[dict] = []
    seen_cursors: set[str] = set()
    cursor: str | None = None
    for _ in range(MAX_LIST_PAGES):
        params = {"cursor": cursor} if cursor else {}
        resp = await asyncio.to_thread(_post_rpc_sync, endpoint_url, "tools/list", params, **kwargs)
        if not resp.get("ok"):
            return resp
        result = resp.get("result") or {}
        page = result.get("tools")
        if not isinstance(page, list):
            return {"ok": False, "error": "bad_response"}
        for item in page:
            if isinstance(item, dict):
                tools.append(item)
                if len(tools) >= MAX_TOOLS_PER_SERVER:
                    return {"ok": True, "tools": tools, "truncated": True}
        nxt = result.get("nextCursor")
        if not isinstance(nxt, str) or not nxt:
            break
        if nxt in seen_cursors:
            return {"ok": False, "error": "cursor_loop"}
        seen_cursors.add(nxt)
        cursor = nxt
    return {"ok": True, "tools": tools, "truncated": False}


async def call_tool(endpoint_url: str, tool_name: str, arguments: dict, **kwargs) -> dict:
    if not isinstance(tool_name, str) or not tool_name:
        return {"ok": False, "error": "bad_tool_name"}
    args = arguments if isinstance(arguments, dict) else {}
    resp = await asyncio.to_thread(
        _post_rpc_sync,
        endpoint_url,
        "tools/call",
        {"name": tool_name, "arguments": args},
        **kwargs,
    )
    if not resp.get("ok"):
        return resp
    text, is_err, is_quota = _extract_tool_text(resp.get("result") or {})
    if is_err:
        return {"ok": False, "error": "quota" if is_quota else "tool_error"}
    return {"ok": True, "text": text}
