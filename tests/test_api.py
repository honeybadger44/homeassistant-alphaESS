import json

import pytest

from custom_components.alphaess_system.api import ApiClient, ApiError


class Response:
    status = 200
    headers = {}

    def __init__(self, body):
        self.body = body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def read(self):
        return json.dumps(self.body).encode()


class Session:
    def __init__(self, body=None):
        self.response = Response(body or {"code": 200, "data": []})
        self.calls = []

    def request(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return self.response


async def test_signed_requests_shared_pacing_and_redirects_disabled():
    now = [1000]
    waits = []

    async def sleep(n):
        waits.append(n)
        now[0] += n

    session = Session()
    a = ApiClient(session, "app", "secret", clock=lambda: now[0], sleep=sleep)
    b = ApiClient(session, "app", "secret", clock=lambda: now[0], sleep=sleep)
    await a.call("getEssList", {})
    await b.call("getOneDateEnergyBySn", {"sysSn": "M", "queryDate": "2026-12-18"})
    assert waits == [15]
    kwargs = session.calls[0][1]
    assert kwargs["allow_redirects"] is False
    assert "secret" not in str(kwargs)
    assert len(kwargs["headers"]["sign"]) == 128


async def test_http_rate_limit_blocks_next_request_without_retry():
    session = Session()
    session.response.status = 429
    session.response.headers = {"Retry-After": "120"}
    api = ApiClient(session, "app", "secret", clock=lambda: 1000)
    with pytest.raises(ApiError):
        await api.call("getEssList", {})
    assert api.next_at >= 1120
    assert len(session.calls) == 1


async def test_openapi_has_no_schedule_read_or_write_capability():
    session = Session()
    api = ApiClient(session, "app", "secret")
    for endpoint in ("setTimeChargeBySn", "getTimeChargeBySn"):
        with pytest.raises(ApiError, match="Unsupported"):
            await api.call(endpoint, {"sysSn": "M"})
    assert not session.calls
