"""HTTP with a local cache in data/raw/.

Energy-Charts rate-limits fast consecutive calls with HTTP 429, so calls run
sequentially, at least two seconds apart, with exponential backoff. A response
is cached only after it parses and validates, so a later run never reads a
truncated or invalid body.
"""

import json
import time
from collections.abc import Callable
from pathlib import Path

import httpx

from .config import RAW

MIN_GAP_S = 2.0
BACKOFF_S = (2, 4, 8, 16, 32)
TIMEOUT_S = 120.0
_last_call = 0.0


def _client(client: httpx.Client | None) -> httpx.Client:
    return client or httpx.Client(timeout=TIMEOUT_S, follow_redirects=True)


def _spaced_get(client: httpx.Client, url: str, sleep: Callable[[float], None]) -> httpx.Response:
    global _last_call
    wait = MIN_GAP_S - (time.monotonic() - _last_call)
    if wait > 0:
        sleep(wait)
    try:
        return client.get(url)
    finally:
        _last_call = time.monotonic()


def get_json(
    url: str,
    cache_name: str,
    validate: Callable[[dict], None],
    client: httpx.Client | None = None,
    *,
    raw: Path | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> dict:
    path = (raw or RAW) / cache_name
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            validate(data)
            return data
        except (ValueError, TypeError, AttributeError, KeyError):
            path.unlink()  # poisoned or mistyped cache: drop it and fetch again

    client = _client(client)
    for attempt in range(len(BACKOFF_S) + 1):
        try:
            resp = _spaced_get(client, url, sleep)
        except httpx.TransportError:  # connection dropped or timed out mid-transfer
            if attempt == len(BACKOFF_S):
                raise
            sleep(BACKOFF_S[attempt])
            continue
        retryable = resp.status_code == 429 or resp.status_code >= 500
        if not retryable:
            resp.raise_for_status()
            try:
                data = resp.json()
            except ValueError:
                retryable = True  # truncated or malformed body
            else:
                validate(data)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(data), encoding="utf-8")
                return data
        if attempt == len(BACKOFF_S):
            resp.raise_for_status()
            raise ValueError(f"Invalid JSON from {url} after {attempt + 1} attempts")
        sleep(BACKOFF_S[attempt])
    raise AssertionError("unreachable")


def get_bytes(
    url: str,
    cache_name: str,
    client: httpx.Client | None = None,
    *,
    raw: Path | None = None,
    validate: Callable[[bytes], None] | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> bytes | None:
    """Download a binary file once. Returns None when the server has no such file (403/404).

    Like get_json, the body is validated before it is cached and a cached file
    that fails validation is dropped and fetched again.
    """
    check = validate or (lambda blob: None)
    path = (raw or RAW) / cache_name
    if path.exists():
        blob = path.read_bytes()
        try:
            check(blob)
            return blob
        except ValueError:
            path.unlink()

    client = _client(client)
    for attempt in range(len(BACKOFF_S) + 1):
        last = attempt == len(BACKOFF_S)
        try:
            resp = client.get(url)
        except httpx.TransportError:
            if last:
                raise
            sleep(BACKOFF_S[attempt])
            continue
        if resp.status_code in (403, 404):  # KNMI's CDN answers 403 for a missing file
            return None
        if resp.status_code >= 500 and not last:
            sleep(BACKOFF_S[attempt])
            continue
        resp.raise_for_status()
        try:
            check(resp.content)
        except ValueError:
            if last:
                raise
            sleep(BACKOFF_S[attempt])
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(resp.content)
        return resp.content
    raise AssertionError("unreachable")
