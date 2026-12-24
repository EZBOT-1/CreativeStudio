"""Local OpenAI-compatible chat transport for connected backend profiles."""
import json
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException, HTTPResponse
import requests

from job_control import Cancelled
from ollama_stream import ResponseSocket

PRESETS = (("LM Studio", 1234), ("llama.cpp", 8080))
MAX_MODELS_BYTES = 1024 * 1024
MAX_EVENT_BYTES = 1024 * 1024


def _url(port, suffix):
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError("Enter a local server port between 1024 and 65535.")
    return f"http://127.0.0.1:{port}/v1/{suffix}"


def _client():
    client = requests.Session()
    client.trust_env = False
    return client


def _status(response):
    code = getattr(response, "status_code", None) or response.status
    if code in (401, 403):
        raise ValueError("This local endpoint requires authentication or denied access. Authenticated endpoints are not supported by this connector.")
    if code != 200:
        raise ValueError(f"Local endpoint returned HTTP {code}.")


def list_models(port):
    with _client() as client, client.get(_url(port, "models"), stream=True, timeout=(2, 4), allow_redirects=False) as response:
        _status(response)
        data = bytearray()
        for part in response.iter_content(8192):
            data.extend(part)
            if len(data) > MAX_MODELS_BYTES:
                raise ValueError("Model list exceeded the local discovery limit.")
        payload = json.loads(data)
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or any(not isinstance(row, dict) or not isinstance(row.get("id"), str) for row in rows):
        raise ValueError("The endpoint did not return an OpenAI-compatible model list.")
    return list(dict.fromkeys(
        row["id"] for row in rows if isinstance(row, dict)
        and isinstance(row.get("id"), str) and 0 < len(row["id"]) <= 512
        and row["id"].strip() == row["id"] and all(ord(c) >= 32 for c in row["id"])
    ))


def discover():
    """Only probe documented conventional loopback ports, on explicit user action."""
    found = []
    for name, port in PRESETS:
        try:
            models = list_models(port)
        except (requests.RequestException, ValueError):
            continue
        found.append({"name": name, "port": port, "models": models})
    return found


@contextmanager
def _post(port, body, cancel):
    from urllib.parse import urlsplit
    endpoint = urlsplit(_url(port, "chat/completions"))

    class CancellableResponse(HTTPResponse):
        def __init__(self, sock, *args, **kwargs):
            super().__init__(ResponseSocket(sock, cancel), *args, **kwargs)

    conn = HTTPConnection(endpoint.hostname, endpoint.port, timeout=5)
    conn.response_class = CancellableResponse
    response = None
    try:
        conn.request("POST", endpoint.path, body=json.dumps(body).encode("utf-8"),
                     headers={"Content-Type": "application/json", "Accept": "text/event-stream",
                              "Connection": "close"})
        response = conn.getresponse()
        yield response
    except (OSError, HTTPException) as error:
        if cancel.is_set():
            raise Cancelled() from error
        raise RuntimeError("Lost the connection to the local chat server.") from error
    finally:
        if response is not None:
            response.close()
        conn.close()


def _events(response, cancel):
    fields = []
    total = 0
    while not cancel.is_set():
        raw = response.readline(MAX_EVENT_BYTES + 1)
        if len(raw) > MAX_EVENT_BYTES:
            raise ValueError("Local endpoint sent an oversized stream line.")
        line = raw.rstrip(b"\r\n")
        if line.startswith(b"data:"):
            value = line[5:].removeprefix(b" ")
            total += len(value) + 1
            if total > MAX_EVENT_BYTES:
                raise ValueError("Local endpoint sent an oversized stream event.")
            fields.append(value)
        elif not line and fields:
            yield b"\n".join(fields)
            fields.clear()
            total = 0
        if not raw:
            return


def stream_chat(port, model, messages, cancel, on_usage=None):
    """Yield text-only OpenAI stream deltas. Never forwards tools, files, or keys."""
    if not isinstance(model, str) or not model or len(model) > 512:
        raise ValueError("Select a model returned by the local server.")
    clean = []
    for message in messages:
        role, content = message.get("role"), message.get("content")
        if role in ("system", "user", "assistant") and isinstance(content, str):
            clean.append({"role": role, "content": content})
    if not clean or cancel.is_set():
        return
    body = {"model": model, "messages": clean, "stream": True, "stream_options": {"include_usage": True}}
    with _post(port, body, cancel) as response:
        _status(response)
        if "text/event-stream" not in response.headers.get("Content-Type", "").lower():
            raise ValueError("The local server did not return a supported chat stream.")
        finished = False
        for payload in _events(response, cancel):
            if cancel.is_set():
                raise Cancelled()
            if payload.strip() == b"[DONE]":
                finished = True
                break
            chunk = json.loads(payload)
            if not isinstance(chunk, dict) or chunk.get("error"):
                raise ValueError("The local server could not finish generation. Check its log and selected model.")
            if on_usage:
                usage = chunk.get("usage")
                timing = chunk.get("timings")
                if isinstance(usage, dict):
                    on_usage(usage, timing if isinstance(timing, dict) else {})
            choices = chunk.get("choices")
            if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
                continue
            choice = choices[0]
            delta = choice.get("delta")
            if isinstance(delta, dict) and isinstance(delta.get("content"), str) and delta["content"]:
                yield delta["content"]
            if choice.get("finish_reason") in ("stop", "length"):
                finished = True
        if cancel.is_set():
            raise Cancelled()
        if not finished:
            raise ValueError("The local server disconnected before completing its reply.")

