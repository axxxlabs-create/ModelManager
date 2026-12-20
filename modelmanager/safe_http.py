"""Small bounded HTTP client for untrusted URLs.

DNS is resolved once per hop, every result is required to be public, and the
socket connects directly to one of those numeric addresses. HTTPS verifies the
original hostname. Environment proxies, cookies and netrc are never consulted.
"""
from __future__ import annotations

from dataclasses import dataclass
import http.client
import ipaddress
import json
import re
import socket
import ssl
import time
from typing import Callable
from urllib.parse import urljoin, urlsplit, urlunsplit

USER_AGENT = "ModelManager/1.0 (+authorized-content-indexer)"
MAX_RESPONSE_BYTES = 3 * 1024 * 1024


class NetworkError(ValueError):
    """Safe, credential-free network error suitable for a job result."""


class ResponseTooLarge(NetworkError):
    """The response exceeded the caller's byte budget."""


@dataclass(frozen=True)
class Response:
    status: int
    headers: dict[str, str]
    body: bytes
    url: str

    @property
    def text(self) -> str:
        # A fixed decoder avoids arbitrary/expensive codec selection by a peer.
        return self.body.decode("utf-8", errors="replace")

    def json(self):
        try:
            return json.loads(self.body)
        except (ValueError, UnicodeError) as exc:
            raise NetworkError("The source did not return valid JSON") from exc


def _public_ip(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value.split("%", 1)[0])
        if getattr(address, "ipv4_mapped", None):
            address = address.ipv4_mapped
        return bool(address.is_global and not address.is_multicast and not address.is_reserved)
    except ValueError:
        return False


def validate_public_url(url: str) -> str:
    """Validate URL syntax and literal hosts without doing network I/O.

    Names are resolved and validated again by ``resolve_public`` at connection
    time. Callers must use ``fetch`` to perform the actual request.
    """
    if not isinstance(url, str) or not url or len(url) > 4096:
        raise NetworkError("Enter a public HTTP or HTTPS URL of at most 4096 characters")
    if any(ord(ch) < 33 or ord(ch) == 127 for ch in url) or "\\" in url:
        raise NetworkError("URL contains invalid characters")
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").rstrip(".").lower()
        port = parsed.port
        if parsed.scheme.lower() not in {"http", "https"} or not host:
            raise NetworkError("Only public HTTP and HTTPS URLs are supported")
        if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
            raise NetworkError("URLs must not contain credentials")
        if port is not None and port not in {80, 443}:
            raise NetworkError("Only HTTP and HTTPS ports 80 and 443 are supported")
        if "%" in host:
            raise NetworkError("Scoped or escaped host addresses are not supported")
        try:
            ipaddress.ip_address(host)
        except ValueError:
            host = host.encode("idna").decode("ascii")
            if len(host) > 253 or not re.fullmatch(r"[a-z0-9.-]+", host):
                raise NetworkError("Invalid hostname")
            if "." not in host or any(not label or len(label) > 63 or label.startswith("-") or label.endswith("-") for label in host.split(".")):
                raise NetworkError("Only fully qualified public hostnames are supported")
            if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".test", ".invalid", ".home", ".lan")):
                raise NetworkError("Local network hosts are not allowed")
        else:
            if not _public_ip(host):
                raise NetworkError("Private or reserved network addresses are not allowed")
        netloc = f"[{host}]" if ":" in host else host
        if port is not None:
            netloc += f":{port}"
        # Percent-encode non-ASCII path/query without changing existing escapes.
        from urllib.parse import quote
        path = quote(parsed.path or "/", safe="/%:@!$&'()*+,;=-._~")
        query = quote(parsed.query, safe="%:@!$&'()*+,;=/?-._~")
        return urlunsplit((parsed.scheme.lower(), netloc, path, query, ""))
    except (UnicodeError, ValueError) as exc:
        if isinstance(exc, NetworkError):
            raise
        raise NetworkError("Invalid public URL") from exc


def resolve_public(host: str, port: int) -> list[tuple[int, str]]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, ValueError) as exc:
        raise NetworkError("The source hostname could not be resolved") from exc
    addresses = []
    for family, _, _, _, sockaddr in infos:
        ip = sockaddr[0]
        if family not in {socket.AF_INET, socket.AF_INET6} or not _public_ip(ip):
            raise NetworkError("The source resolves to a private or reserved address")
        if (family, ip) not in addresses:
            addresses.append((family, ip))
    if not addresses:
        raise NetworkError("The source hostname has no public address")
    return addresses[:8]


def _connect(host: str, port: int, addresses: list[tuple[int, str]], timeout: float, tls: bool):
    """Connect to vetted numeric addresses; no second hostname lookup occurs."""
    deadline = time.monotonic() + timeout
    for family, ip in addresses:
        sock = None
        try:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            sock = socket.socket(family, socket.SOCK_STREAM)
            sock.settimeout(min(remaining, 6.0))
            # Python socket.connect receives a numeric literal, not the host.
            target = (ip, port, 0, 0) if family == socket.AF_INET6 else (ip, port)
            sock.connect(target)
            if tls:
                context = ssl.create_default_context()
                sock = context.wrap_socket(sock, server_hostname=host)
            return sock
        except (OSError, ssl.SSLError):
            if sock is not None:
                sock.close()
    raise NetworkError("The source connection failed or timed out")


def _one_request(url: str, method: str, headers: dict[str, str], body: bytes | None, max_bytes: int, timeout: float) -> Response:
    parsed = urlsplit(url)
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    host = parsed.hostname
    addresses = resolve_public(host, port)
    started = time.monotonic()
    conn = http.client.HTTPConnection(host, port=port, timeout=timeout)
    try:
        conn.sock = _connect(host, port, addresses, timeout, parsed.scheme == "https")
        target = urlunsplit(("", "", parsed.path or "/", parsed.query, ""))
        conn.request(method, target, body=body, headers=headers)
        response = conn.getresponse()
        response_headers = {k.lower(): v for k, v in response.getheaders()}
        encoding = response_headers.get("content-encoding", "identity").strip().lower()
        if encoding not in {"", "identity"}:
            raise NetworkError("Compressed source responses are not accepted")
        length = response_headers.get("content-length")
        if length is not None:
            try:
                numeric_length = int(length)
            except (ValueError, TypeError) as exc:
                raise NetworkError("The source sent an invalid content length") from exc
            if numeric_length < 0 or (method != "HEAD" and numeric_length > max_bytes):
                raise ResponseTooLarge("The source response exceeds the size limit")
        chunks = []
        total = 0
        if method != "HEAD":
            while True:
                remaining = timeout - (time.monotonic() - started)
                if remaining <= 0:
                    raise NetworkError("The source response timed out")
                # HTTPResponse may own the socket after a Connection: close
                # response. Its buffered reader still enforces the socket's
                # read timeout; read1 performs at most one underlying read.
                if conn.sock is not None:
                    conn.sock.settimeout(min(remaining, 6.0))
                chunk = response.read1(min(65536, max_bytes - total + 1))
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise ResponseTooLarge("The source response exceeds the size limit")
                chunks.append(chunk)
        return Response(response.status, response_headers, b"".join(chunks), url)
    except NetworkError:
        raise
    except (OSError, ssl.SSLError, http.client.HTTPException, ValueError) as exc:
        # Never include raw exception strings: they can contain API tokens.
        raise NetworkError("The source request failed or returned an invalid response") from exc
    finally:
        conn.close()


def fetch(url: str, *, method: str = "GET", headers: dict[str, str] | None = None,
          body: bytes | None = None, max_bytes: int = MAX_RESPONSE_BYTES,
          timeout: float = 15.0, max_redirects: int = 3,
          allowed_hosts: set[str] | None = None,
          check_redirect: Callable[[str], bool] | None = None) -> Response:
    """Fetch a public URL with bounded redirects and responses.

    ``allowed_hosts`` is mandatory for credentialed or non-GET requests. API
    requests should set ``max_redirects=0``. Redirects never forward auth or a
    request body. Caller-provided Host/Cookie/proxy headers are prohibited.
    """
    current = validate_public_url(url)
    method = method.upper()
    if method not in {"GET", "HEAD", "POST"}:
        raise NetworkError("Unsupported HTTP method")
    max_bytes = min(max(1, int(max_bytes)), 64 * 1024 * 1024)
    timeout = min(max(float(timeout), 1.0), 30.0)
    max_redirects = min(max(int(max_redirects), 0), 4)
    custom = {}
    for key, value in (headers or {}).items():
        if not isinstance(key, str) or not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9-]+", key) or any(c in value for c in "\r\n\x00"):
            raise NetworkError("Invalid request header")
        if key.lower() in {"host", "cookie", "proxy-authorization", "connection", "accept-encoding", "content-length", "transfer-encoding"}:
            raise NetworkError("Unsafe request header")
        custom[key] = value
    if (method == "POST" or any(k.lower() == "authorization" for k in custom)) and not allowed_hosts:
        raise NetworkError("Credentialed requests require an exact provider host allowlist")
    if body is not None and (method != "POST" or len(body) > 65536):
        raise NetworkError("Unsupported request body")
    for hop in range(max_redirects + 1):
        host = urlsplit(current).hostname
        if allowed_hosts is not None and host not in allowed_hosts:
            raise NetworkError("The provider URL is outside its allowed host")
        request_headers = {"User-Agent": USER_AGENT, "Accept": "*/*", "Accept-Encoding": "identity", "Connection": "close", **custom}
        response = _one_request(current, method, request_headers, body, max_bytes, timeout)
        if response.status not in {301, 302, 303, 307, 308}:
            return response
        if hop == max_redirects:
            raise NetworkError("The source redirected too many times")
        location = response.headers.get("location")
        if not location:
            raise NetworkError("The source redirect is missing a destination")
        destination = validate_public_url(urljoin(current, location))
        if check_redirect is not None and not check_redirect(destination):
            raise NetworkError("The source redirect is not permitted")
        current = destination
        custom = {k: v for k, v in custom.items() if k.lower() not in {"authorization", "content-type"}}
        method = "GET" if method == "POST" else method
        body = None
    raise NetworkError("The source redirect limit was exceeded")
