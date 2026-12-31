"""The Fonsuma API over HTTPS, using only the standard library.

Two rules shape this file.

The key comes from FONSUMA_API_KEY, leaves only in the Authorization header, and is never sent along a redirect.

A request that Fonsuma may have received is never reported as one it did not receive. NotSent means that no connection
was made, so nothing can have happened. NoReply means that the request left and no usable answer came back.
"""
from __future__ import annotations

import functools
import http.client
import json
import re
import ssl
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode, urlsplit

from . import __version__

SITE = "https://fonsuma.com"
LOCAL = ("localhost", "127.0.0.1", "::1")
MOST_BYTES = 256 * 1024 * 1024
KEY_LIKE = re.compile(r"fsk_[A-Za-z0-9_-]{8,}")
pause = time.sleep


class NotSent(Exception):
    """No connection was made. Nothing can have been received."""


class NoReply(Exception):
    """The request left, and no usable answer came back. Fonsuma may have acted on it."""


class Refused(Exception):
    """Fonsuma answered with an error of its own."""

    def __init__(self, status: int, code: str, message: str, wait: Optional[float] = None, request: Optional[str] = None) -> None:
        super().__init__(message)
        self.status, self.code, self.message, self.wait, self.request = status, code, message, wait, request

    @property
    def facts(self) -> Dict[str, Any]:
        """For programs. The request number helps support to find what happened."""
        return {"code": self.code, "message": self.message, **({"request_id": self.request} if self.request else {})}


class Setup(Exception):
    """The environment is not usable. The argument names a message in words.py."""


class Reply:
    def __init__(self, status: int, headers: Dict[str, str], raw: bytes) -> None:
        self.status, self.headers, self.raw = status, headers, raw
        self.data: Dict[str, Any] = {}

    @property
    def wait(self) -> Optional[float]:
        return seconds(self.headers.get("retry-after"))


def mapping(value: Any) -> Dict[str, Any]:
    """A part of a reply that should be an object. Anything else counts as empty, so odd replies cannot break the display."""
    return value if isinstance(value, dict) else {}


def listing(value: Any) -> List[Dict[str, Any]]:
    """The same for a part that should be a list of objects."""
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def texts(value: Any) -> List[str]:
    """The same for a part that should be a list of words."""
    return [x for x in value if isinstance(x, str)] if isinstance(value, list) else []


def seconds(value: Optional[str]) -> Optional[float]:
    return min(float(value), 3600.0) if value and re.fullmatch(r"\d{1,9}", value.strip()) else None


def read_json(text: str) -> Any:
    """A 19-digit product number survives Python but not the next program that reads it, so it becomes text here."""
    def whole(digits: str) -> Any:
        return int(digits) if len(digits) < 16 or abs(int(digits)) < 2 ** 53 else digits

    def never(name: str) -> Any:
        raise ValueError(name)

    return json.loads(text, parse_int=whole, parse_constant=never)


def base_url(value: Optional[str]) -> str:
    """https anywhere, http only on this computer: the key travels in a header."""
    raw = (value or "").strip().rstrip("/") or SITE
    try:
        parts = urlsplit(raw)
        host, _ = (parts.hostname or "").lower(), parts.port
    except ValueError:
        raise Setup("base_url") from None
    safe = parts.scheme == "https" or (parts.scheme == "http" and host in LOCAL)
    if not host or not safe or "@" in parts.netloc or parts.query or parts.fragment or re.search(r"[\s\x00-\x1f\\]", raw):
        raise Setup("base_url")
    return raw


def api_key(value: Optional[str]) -> str:
    """Another service's key, pasted into the wrong variable, must not be sent to Fonsuma."""
    key = (value or "").strip()
    if key and not re.fullmatch(r"fsk_[\x21-\x7e]{4,200}", key):
        raise Setup("key_text")
    return key


class _Stay(urllib.request.HTTPRedirectHandler):
    """Never follow a redirect. The key would travel with it."""

    def redirect_request(self, *_: Any) -> None:
        return None


@functools.lru_cache(maxsize=1)
def _trust() -> ssl.SSLContext:
    return ssl.create_default_context()


def _opener(url: str) -> Tuple[Any, Dict[str, bool]]:
    """An opener, and a note of whether a connection was ever made. That decides between NotSent and NoReply."""
    seen = {"connected": False}

    class Noting:
        timeout: Any
        sock: Any

        def connect(self) -> None:
            whole, self.timeout = self.timeout, min(self.timeout, 15)
            super().connect()      # type: ignore[misc]
            self.sock.settimeout(whole)
            seen["connected"] = True

    class Plain(Noting, http.client.HTTPConnection):
        pass

    class Secure(Noting, http.client.HTTPSConnection):
        pass

    class OpenPlain(urllib.request.HTTPHandler):
        def http_open(self, req: Any) -> Any:
            return self.do_open(Plain, req)

    class OpenSecure(urllib.request.HTTPSHandler):
        def https_open(self, req: Any) -> Any:
            return self.do_open(Secure, req, context=_trust())

    # A proxy would see the key of an http request to this computer. An https request only gives it the host name.
    proxies = urllib.request.ProxyHandler({} if urlsplit(url).scheme == "http" else None)
    return urllib.request.build_opener(proxies, OpenPlain(), OpenSecure(), _Stay()), seen


def _read(got: Any) -> bytes:
    """All of it, or an error. A file cut off half way would otherwise look complete."""
    content = got.read(MOST_BYTES + 1)
    if len(content) > MOST_BYTES or getattr(got, "length", None):
        raise http.client.HTTPException("the reply is incomplete or too large")
    return content


class Client:
    def __init__(self, key: str, base: str, timeout: float = 60.0) -> None:
        self.key, self.base, self.timeout = key, base, timeout

    def need_key(self) -> None:
        if not self.key:
            raise Setup("key_missing")

    def call(self, method: str, path: str, body: Optional[dict] = None, *, auth: str = "need", query: Optional[dict] = None,
             order: Optional[str] = None, prefer: Optional[str] = None, raw: bool = False, timeout: Optional[float] = None) -> Reply:
        """One request, sent once. ``auth`` is need, use (send the key if there is one) or no."""
        if auth == "need":
            self.need_key()
        url = self.base + path + ("?" + urlencode(query) if query else "")
        headers = {"User-Agent": f"fonsuma-cli/{__version__}", "Accept": "*/*" if raw else "application/json"}
        if self.key and auth != "no":
            headers["Authorization"] = f"Bearer {self.key}"
        if order:
            headers["Idempotency-Key"] = order
        if prefer:
            headers["Prefer"] = prefer
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        opener, seen = _opener(url)
        try:
            try:
                with opener.open(urllib.request.Request(url, data=data, headers=headers, method=method), timeout=timeout or self.timeout) as got:
                    status, head, content = got.status, got.headers, _read(got)
            except urllib.error.HTTPError as error:
                with error:
                    status, head, content = error.code, error.headers, _read(error)
        except (OSError, http.client.HTTPException) as error:
            reason = getattr(error, "reason", error)
            if seen["connected"]:
                raise NoReply(type(reason).__name__) from None
            name = "certificate" if isinstance(reason, ssl.SSLCertVerificationError) else type(reason).__name__
            raise NotSent(name) from None
        reply = Reply(status, {k.lower(): v for k, v in (head.items() if head else [])}, content)
        if raw and status < 300:
            return reply
        try:
            parsed = read_json(content.decode("utf-8"))
        except ValueError:
            parsed = None
        if status >= 400:
            said = mapping(mapping(parsed).get("error"))
            if isinstance(said.get("code"), str):
                raise Refused(status, said["code"], str(said.get("message") or said["code"]), reply.wait, reply.headers.get("x-request-id"))
            raise NoReply(f"HTTP {status}")      # a gateway's own error page says nothing about what Fonsuma did
        if status >= 300 or not isinstance(parsed, dict):
            raise NoReply(f"HTTP {status}, not JSON" if status < 300 else f"HTTP {status}, redirect")
        reply.data = parsed
        return reply

    def ask(self, method: str, path: str, body: Optional[dict] = None, *, pauses: tuple = (1, 3, 6), **options: Any) -> Reply:
        """For requests that cost nothing and can be repeated. Waits out short interruptions."""
        for wait in (*pauses, None):
            try:
                return self.call(method, path, body, **options)
            except (NotSent, NoReply) as error:
                if wait is None or str(error) == "certificate":
                    raise
            except Refused as error:
                if wait is None or error.code not in ("too_many_requests", "internal_error"):
                    raise
                wait = max(wait, min(error.wait or 0, 60))
            pause(wait)
        raise AssertionError("unreachable")
