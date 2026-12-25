"""Bounded HTTPS JSON requests. No redirects, cookies or retries."""

import asyncio
import http.client
import ipaddress
import json
import os
import socket
import ssl
import time
from urllib.parse import urlsplit

try:
    import certifi
except ImportError:
    certifi = None

from .types import CheckError


def strict_json(text):
    def unique(items):
        obj = dict(items)
        if len(obj) != len(items):
            raise ValueError("Repeated key")
        return obj

    def reject(value):
        raise ValueError("Non-finite number")

    return json.loads(text, object_pairs_hook=unique, parse_constant=reject)


class PublicHTTPS(http.client.HTTPSConnection):
    """Connect to the checked address, keeping the original TLS hostname."""

    def connect(self):
        answers = socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
        if not answers or any(
            not ipaddress.ip_address(a[4][0]).is_global
            or ipaddress.ip_address(a[4][0]).is_multicast
            for a in answers
        ):
            raise CheckError(
                "unsafe_endpoint", "The API must resolve to public addresses."
            )
        last = None
        end = time.monotonic() + self.timeout
        for family, kind, proto, _, address in answers:
            sock = socket.socket(family, kind, proto)
            try:
                sock.settimeout(max(0.1, end - time.monotonic()))
                sock.connect(address)
                self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
                return
            except OSError as exc:
                sock.close()
                last = exc
                if time.monotonic() >= end or isinstance(exc, ssl.SSLError):
                    break
        raise last


def _status(response, source):
    status = response.status
    if status in (200, 201):
        return
    if status == 429 or (
        status == 403
        and (
            response.getheader("X-RateLimit-Remaining") == "0"
            or response.getheader("Retry-After")
        )
    ):
        retry = response.getheader("Retry-After", "")
        reset = response.getheader("X-RateLimit-Reset", "")
        wait = int(retry) if retry.isdigit() and len(retry) < 10 else None
        if wait is None and reset.isdigit() and len(reset) <= 12:
            wait = max(1, int(reset) - int(time.time()))
        raise CheckError(source + "_rate_limit", "Rate limited. Try again later.", wait)
    detail = {
        401: ("auth", "Check the API credential."),
        403: ("forbidden", "Access denied. Check permissions."),
        404: ("missing", "The requested resource is unavailable."),
        400: (
            "request",
            "The API rejected the request. Check model settings and input size.",
        ),
        413: ("size", "The API input limit was exceeded."),
    }
    code, msg = detail.get(status, ("http", f"API returned HTTP {status}."))
    raise CheckError(source + "_" + code, msg)


def _request(url, headers, payload, timeout, cap, source, method):
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username is not None
        or parts.fragment
        or parts.port not in (None, 443)
    ):
        raise CheckError(
            "unsafe_endpoint", "Only approved HTTPS endpoints are allowed."
        )
    context = ssl.create_default_context(cafile=certifi.where() if certifi else None)
    proxy = urlsplit(os.getenv("HTTPS_PROXY", ""))
    trusted = {
        "api.github.com",
        "api.openai.com",
        "api.x.ai",
        "api.anthropic.com",
        "generativelanguage.googleapis.com",
    }
    if proxy.scheme == "http" and proxy.hostname and parts.hostname in trusted:
        conn = http.client.HTTPSConnection(
            proxy.hostname, proxy.port or 80, timeout=timeout, context=context
        )
        conn.set_tunnel(parts.hostname, 443)
    else:
        conn = PublicHTTPS(parts.hostname, timeout=timeout, context=context)
    target = parts.path + ("?" + parts.query if parts.query else "")
    body = None
    headers = {"User-Agent": "DocDrift/0.2", "Accept": "application/json", **headers}
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode()
        headers["Content-Type"] = "application/json"
    end = time.monotonic() + timeout
    try:
        conn.request(
            method or ("GET" if body is None else "POST"),
            target,
            body=body,
            headers=headers,
        )
        with conn.getresponse() as response:
            _status(response, source)
            if response.length is not None and response.length > cap:
                raise CheckError(source + "_size", "Response exceeds the safety limit.")
            raw = bytearray()
            while len(raw) <= cap:
                if time.monotonic() > end:
                    raise TimeoutError
                part = response.read1(min(65536, cap + 1 - len(raw)))
                if not part:
                    break
                raw.extend(part)
            if len(raw) > cap:
                raise CheckError(source + "_size", "Response exceeds the safety limit.")
            return strict_json(raw.decode("utf-8"))
    finally:
        conn.close()


async def request(
    url,
    headers,
    *,
    payload=None,
    timeout=10,
    cap=2_000_000,
    source="github",
    method=None,
):
    try:
        async with asyncio.timeout(timeout):
            return await asyncio.to_thread(
                _request, url, headers, payload, timeout, cap, source, method
            )
    except TimeoutError:
        raise CheckError(source + "_timeout", "API request timed out.") from None
    except (OSError, http.client.HTTPException):
        raise CheckError(
            source + "_network", "Could not reach the API over HTTPS."
        ) from None
    except (ValueError, RecursionError):
        raise CheckError(source + "_format", "API returned invalid data.") from None
