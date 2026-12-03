import json

import httpx
import pytest

from dutch_ppa.fetch import get_bytes, get_json


class Bad(ValueError):
    pass


def must_have_price(raw: dict) -> None:
    if "price" not in raw:
        raise Bad("no price")


def test_fetch_retries_429_and_does_not_cache_invalid(tmp_path):
    cache = tmp_path / "x.json"
    seen = []
    sleeps = []

    def handler(request):
        seen.append(request.url)
        n = len(seen)
        assert not cache.exists(), "cache written before a valid response"
        if n == 1:
            return httpx.Response(429)
        if n == 2:
            return httpx.Response(200, content=b'{"price": [1, 2')  # truncated
        return httpx.Response(200, json={"price": [1, 2]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    out = get_json(
        "https://e.test/p", "x.json", must_have_price, client, raw=tmp_path, sleep=sleeps.append
    )
    assert out == {"price": [1, 2]}
    assert len(seen) == 3
    assert json.loads(cache.read_text()) == out
    assert [s for s in sleeps if s >= 2] == [2, 4]  # backoff after the 429 and the bad body


def test_existing_cache_is_read_without_http(tmp_path):
    (tmp_path / "x.json").write_text('{"price": [9]}')

    def handler(request):
        raise AssertionError("HTTP called despite cache")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert get_json(
        "https://e.test/p", "x.json", must_have_price, client, raw=tmp_path, sleep=lambda s: None
    ) == {"price": [9]}


def test_poisoned_cache_is_discarded_and_refetched(tmp_path):
    (tmp_path / "x.json").write_text('{"price": [1, ')
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"price": [3]}))
    )
    assert get_json(
        "https://e.test/p", "x.json", must_have_price, client, raw=tmp_path, sleep=lambda s: None
    ) == {"price": [3]}
    assert json.loads((tmp_path / "x.json").read_text()) == {"price": [3]}


def test_validation_failure_raises_and_never_caches(tmp_path):
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"nope": 1}))
    )
    with pytest.raises(Bad):
        get_json(
            "https://e.test/p",
            "x.json",
            must_have_price,
            client,
            raw=tmp_path,
            sleep=lambda s: None,
        )
    assert not (tmp_path / "x.json").exists()


def test_gives_up_after_backoff_schedule(tmp_path):
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(429)))
    sleeps = []
    with pytest.raises(httpx.HTTPStatusError):
        get_json(
            "https://e.test/p", "x.json", must_have_price, client, raw=tmp_path, sleep=sleeps.append
        )
    assert [s for s in sleeps if s >= 2] == [2, 4, 8, 16, 32]


def test_get_bytes_caches_and_reports_missing(tmp_path):
    def handler(request):
        if "missing" in str(request.url):
            return httpx.Response(404)
        if "absent" in str(request.url):
            return httpx.Response(403)  # KNMI's CDN answers 403 for a file that does not exist
        return httpx.Response(200, content=b"PK")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert get_bytes("https://k.test/a.zip", "a.zip", client, raw=tmp_path) == b"PK"
    assert (tmp_path / "a.zip").read_bytes() == b"PK"
    assert get_bytes("https://k.test/missing.zip", "m.zip", client, raw=tmp_path) is None
    assert not (tmp_path / "m.zip").exists()
    assert get_bytes("https://k.test/absent.zip", "b.zip", client, raw=tmp_path) is None


def test_dropped_connection_is_retried(tmp_path):
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            raise httpx.RemoteProtocolError("peer closed connection mid-body", request=request)
        return httpx.Response(200, json={"price": [7]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    out = get_json(
        "https://e.test/p", "x.json", must_have_price, client, raw=tmp_path, sleep=lambda s: None
    )
    assert out == {"price": [7]} and len(calls) == 2


def test_mistyped_cache_is_refetched(tmp_path):
    # Valid JSON of the wrong shape: a validator reading raw.get(...) raises AttributeError.
    (tmp_path / "x.json").write_text("[1, 2]")

    def uses_get(raw):
        if raw.get("price") is None:
            raise ValueError("no price")

    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"price": [4]}))
    )
    out = get_json(
        "https://e.test/p", "x.json", uses_get, client, raw=tmp_path, sleep=lambda s: None
    )
    assert out == {"price": [4]}


def is_pk(blob: bytes) -> None:
    if not blob.startswith(b"PK"):
        raise ValueError("not a zip")


def test_get_bytes_validates_retries_and_never_caches_bad_body(tmp_path):
    calls = []

    def handler(request):
        calls.append(1)
        assert not (tmp_path / "z.zip").exists(), "cache written before a valid body"
        if len(calls) == 1:
            raise httpx.ReadTimeout("slow", request=request)
        if len(calls) == 2:
            return httpx.Response(200, content=b"<html>error page</html>")
        return httpx.Response(200, content=b"PK-good")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    out = get_bytes(
        "https://k.test/z.zip", "z.zip", client, raw=tmp_path, validate=is_pk, sleep=lambda s: None
    )
    assert out == b"PK-good" and len(calls) == 3
    assert (tmp_path / "z.zip").read_bytes() == b"PK-good"


def test_get_bytes_discards_corrupt_cache(tmp_path):
    (tmp_path / "z.zip").write_bytes(b"truncated")
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"PK-new"))
    )
    out = get_bytes(
        "https://k.test/z.zip", "z.zip", client, raw=tmp_path, validate=is_pk, sleep=lambda s: None
    )
    assert out == b"PK-new"
