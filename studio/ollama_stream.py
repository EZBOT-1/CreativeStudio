"""Cancellable streaming with no response idle deadline, for local Ollama."""
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException, HTTPResponse
from urllib.parse import urlsplit
import io
import json as codec
import socket

from requests import ConnectionError, HTTPError
from job_control import Cancelled


class CancelReader(io.RawIOBase):
    def __init__(self, source, cancel):
        super().__init__()
        self.source = source
        self.cancel = cancel

    def readable(self):
        return True

    def readinto(self, buffer):
        while True:
            if self.cancel.is_set():
                raise Cancelled()
            try:
                return self.source.recv_into(buffer)
            except socket.timeout:
                # A polling tick, not a request deadline. Let the buffered
                # HTTP parser keep any partial header or token received.
                continue

    def close(self):
        try:
            self.source.close()
        finally:
            super().close()


class ResponseSocket:
    def __init__(self, source, cancel):
        self.source = source
        self.cancel = cancel

    def makefile(self, mode):
        assert mode == 'rb'
        sock = self.source.dup()
        sock.settimeout(.2)
        return io.BufferedReader(CancelReader(sock, self.cancel))


class Reply:
    def __init__(self, response, cancel):
        self.response, self.cancel = response, cancel
        self.status_code = response.status
        self.ok = 200 <= response.status < 300

    def raise_for_status(self):
        if not self.ok:
            raise HTTPError(f'Ollama returned HTTP {self.status_code} ({self.response.reason}).')

    def json(self):
        data = self.response.read(1024 * 1024 + 1)
        if self.cancel.is_set():
            raise Cancelled()
        if len(data) > 1024 * 1024:
            raise ValueError('Ollama error response was too large.')
        return codec.loads(data)

    def iter_lines(self):
        while True:
            if self.cancel.is_set():
                raise Cancelled()
            line = self.response.readline()
            if not line:
                return
            yield line


@contextmanager
def open_chat(url, *, json, cancel, connect_timeout=15):
    endpoint = urlsplit(url)
    if (endpoint.scheme, endpoint.hostname, endpoint.path) != ('http', '127.0.0.1', '/api/chat') or endpoint.username or endpoint.query or endpoint.fragment:
        raise ValueError('Chat streaming is available only on the local Ollama endpoint.')
    if cancel.is_set():
        raise Cancelled()

    class CancellableResponse(HTTPResponse):
        def __init__(self, sock, *args, **kwargs):
            super().__init__(ResponseSocket(sock, cancel), *args, **kwargs)

    conn = HTTPConnection(endpoint.hostname, endpoint.port, timeout=connect_timeout)
    conn.response_class = CancellableResponse
    response = None
    try:
        conn.request('POST', endpoint.path, body=codec.dumps(json).encode('utf-8'),
                     headers={'Content-Type': 'application/json', 'Connection': 'close'})
        response = conn.getresponse()
        yield Reply(response, cancel)
        if cancel.is_set():
            raise Cancelled()
    except (OSError, HTTPException) as error:
        if cancel.is_set():
            raise Cancelled() from error
        raise ConnectionError('Lost connection to local Ollama: ' + str(error)) from error
    finally:
        if response is not None:
            response.close()
        conn.close()

