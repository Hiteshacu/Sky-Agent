"""Connections to an online AI that stay open. A new secure connection takes several trips to the service and back, half a second and more if it is far away,
and a task asks many short questions. So a connection is used again, and one is made ready while the user still speaks. Nothing is sent before there is a question."""
from __future__ import annotations

import http.client
import io
import select
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

KEEP = 45.0  # seconds: services close a line that is silent for a minute
MOST = 4  # lines to one service that wait for the next question
_GONE = (http.client.RemoteDisconnected, http.client.CannotSendRequest, http.client.BadStatusLine, ConnectionResetError, ConnectionAbortedError, BrokenPipeError, ssl.SSLEOFError, ssl.SSLZeroReturnError)


class Answer(io.BytesIO):
    """What came back, read already."""

    def __init__(self, status: int, headers: Any, body: bytes) -> None:
        super().__init__(body)
        self.status, self.headers = status, headers


class Lines:
    """``open`` works as the one of urllib, for services that are asked again and again."""

    def __init__(self, plain: urllib.request.OpenerDirector) -> None:
        self.plain = plain  # for everything but https, and for a proxy that wants a password
        self._idle: dict[str, list[tuple[http.client.HTTPSConnection, float]]] = {}
        self._lock = threading.Lock()
        self._context: ssl.SSLContext | None = None

    def open(self, request: urllib.request.Request, timeout: float) -> Any:
        parts = urllib.parse.urlsplit(request.full_url)
        if parts.scheme != "https" or (proxy := self._proxy(parts.hostname or "")) is None:
            return self.plain.open(request, timeout=timeout)
        body: Any = request.data
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        while True:
            line = self._take(parts.netloc)
            again = line is not None
            if line is None:
                line = self._new(parts.netloc, proxy, timeout)
            try:
                if line.sock is None:
                    try:
                        line.connect()
                    except OSError as error:  # as urllib says it: there is no line at all
                        raise urllib.error.URLError(error) from error
                line.sock.settimeout(timeout)
                line.request(request.get_method(), path, body, dict(request.header_items()))
                reply = line.getresponse()
            except _GONE:
                line.close()
                if again:  # the service had closed it meanwhile, and has read nothing of the question
                    continue
                raise
            except BaseException:
                line.close()
                raise
            try:
                answer = Answer(reply.status, reply.headers, reply.read())
            except BaseException:
                line.close()
                raise
            if reply.will_close:
                line.close()
            else:
                self._put(parts.netloc, line)
            if not 200 <= reply.status < 300:  # also a redirect: the key goes to no other address
                raise urllib.error.HTTPError(request.full_url, reply.status, reply.reason, reply.headers, answer)
            return answer

    def warm(self, url: str) -> None:
        """Have a line ready."""
        parts = urllib.parse.urlsplit(url)
        with self._lock:
            ready = any(time.monotonic() - at < KEEP / 2 for _, at in self._idle.get(parts.netloc, ()))
        if ready or parts.scheme != "https":
            return

        def work() -> None:
            try:
                if (proxy := self._proxy(parts.hostname or "")) is not None:
                    line = self._new(parts.netloc, proxy, 10.0)
                    line.connect()
                    self._put(parts.netloc, line)
            except (OSError, http.client.HTTPException, ValueError):
                pass  # the question itself will tell what is wrong

        threading.Thread(target=work, name="sky-line", daemon=True).start()

    # ------------------------------------------------------------------ inside

    @staticmethod
    def _proxy(host: str) -> str | None:
        """The proxy of this computer as "host:port", "" without one, None if urllib has to do it."""
        found = urllib.request.getproxies().get("https", "")
        if not found or urllib.request.proxy_bypass(host):
            return ""
        parts = urllib.parse.urlsplit(found if "://" in found else f"http://{found}")
        return None if parts.scheme != "http" or parts.username or not parts.hostname else f"{parts.hostname}:{parts.port or 80}"

    def _new(self, place: str, proxy: str, timeout: float) -> http.client.HTTPSConnection:
        if self._context is None:
            self._context = ssl.create_default_context()  # reading the certificates of Windows takes a moment too
        line = http.client.HTTPSConnection(proxy or place, timeout=timeout, context=self._context)
        if proxy:
            host, _, port = place.partition(":")
            line.set_tunnel(host, int(port or 443))
        return line

    def _take(self, place: str) -> http.client.HTTPSConnection | None:
        while True:
            with self._lock:
                waiting = self._idle.get(place)
                if not waiting:
                    return None
                line, at = waiting.pop()
            if time.monotonic() - at < KEEP and line.sock is not None and not select.select([line.sock], [], [], 0)[0]:  # something to read before a question: it says goodbye
                return line
            line.close()

    def _put(self, place: str, line: http.client.HTTPSConnection) -> None:
        with self._lock:
            waiting = self._idle.setdefault(place, [])
            waiting.append((line, time.monotonic()))
            old = [waiting.pop(0) for _ in range(len(waiting) - MOST)]
        for other, _ in old:
            other.close()
