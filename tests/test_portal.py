"""Offline portal transport and site identity tests; all credentials are synthetic."""

import asyncio
import json

import pytest

from custom_components.alphaess_system.portal import PortalClient, PortalError, normalize_status


class Content:
    def __init__(self, body):
        self.body = json.dumps(body).encode()

    async def read(self, size):
        chunk, self.body = self.body[:size], self.body[size:]
        return chunk


class Response:
    def __init__(self, body, status=200, headers=None):
        self.content = Content(body)
        self.status, self.headers = status, headers or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass


class Session:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return self.responses.pop(0)


def token(access="access-sentinel", refresh="refresh-sentinel"):
    return {"accessToken": access, "refreshToken": refresh, "expiresIn": 3600}


def saved(expires=4000):
    return {
        "endpoint": "https://au.alphaess.com/api",
        "access_token": "old-access",
        "refresh_token": "old-refresh",
        "expires_at": expires,
    }


def make_client(responses, stored=None):
    session, now, persisted = Session(responses), [1000.0], []

    async def sleep(seconds):
        now[0] += seconds

    async def persist(value):
        persisted.append(dict(value))

    client = PortalClient(
        session,
        "owner@example.invalid",
        "password-sentinel",
        "MASTER",
        "FOLLOWER",
        stored=stored,
        persist=persist,
        clock=lambda: now[0],
        sleep=sleep,
    )
    return client, session, now, persisted


async def test_login_saves_session_before_read_and_never_sends_plain_password():
    client, session, _, persisted = make_client(
        [Response({"endPoint": "https://au.alphaess.com/api"}), Response(token()), Response({"power": {"soc": 51}})]
    )
    await client.read_status("site-1")
    assert len(session.calls) == 3
    assert persisted[0]["refresh_token"] == "refresh-sentinel"
    assert "password-sentinel" not in str(session.calls)
    assert session.calls[1][0] == "POST" and session.calls[1][1].endswith("/users-center/sessions")
    assert all(call[2]["allow_redirects"] is False for call in session.calls)
    assert "Authorization" not in session.calls[0][2]["headers"]
    assert "Authorization" not in session.calls[1][2]["headers"]
    assert session.calls[2][2]["headers"]["Authorization"] == "Bearer access-sentinel"


async def test_restart_reuses_session_without_login():
    client, session, _, persisted = make_client([Response({"power": {}})], saved())
    await client.read_status("site")
    assert len(session.calls) == 1 and not persisted


async def test_expired_token_rotates_once_under_concurrent_reads():
    client, session, _, persisted = make_client(
        [Response(token("new-access", "new-refresh")), Response({"power": {}}), Response({"power": {}})], saved(999)
    )
    await asyncio.gather(client.read_status("site"), client.read_settings("site"))
    assert len([x for x in session.calls if x[0] == "POST"]) == 1
    assert persisted[0]["refresh_token"] == "new-refresh"


async def test_rejected_refresh_uses_saved_password_once():
    client, session, _, _ = make_client(
        [
            Response({}, 401),
            Response({"endPoint": "https://au.alphaess.com/api"}),
            Response(token()),
            Response({"power": {}}),
        ],
        saved(999),
    )
    await client.read_status("site")
    assert sum(x[1].endswith("/users-center/sessions") for x in session.calls) == 1


async def test_auth_rejection_stops_automatic_login_loop():
    client, session, _, _ = make_client(
        [Response({"endPoint": "https://au.alphaess.com/api"}), Response({"message": "password-sentinel"}, 401)]
    )
    for _ in range(2):
        with pytest.raises(PortalError, match="authentication") as error:
            await client.read_status("site")
        assert "password-sentinel" not in str(error.value)
    assert len(session.calls) == 2


async def test_rate_limit_is_shared_with_subsequent_calls_and_no_retry():
    client, session, _, _ = make_client([Response({}, 429, {"Retry-After": "120"})], saved())
    for _ in range(2):
        with pytest.raises(PortalError, match="rate"):
            await client.read_status("site")
    assert len(session.calls) == 1


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://au.alphaess.com/api",
        "https://alphaess.com.evil.invalid/api",
        "https://user:pass@au.alphaess.com/api",
        "https://au.alphaess.com:444/api",
        "https://au.alphaess.com/api?x=1",
    ],
)
async def test_region_validation_prevents_credential_forwarding(endpoint):
    client, session, _, _ = make_client([Response({"endPoint": endpoint})])
    with pytest.raises(PortalError):
        await client.read_status("site")
    assert len(session.calls) == 1


async def test_saved_endpoint_is_validated_before_bearer_header_is_used():
    stored = saved()
    stored["endpoint"] = "https://evil.invalid"
    client, session, _, _ = make_client([], stored)
    with pytest.raises(PortalError):
        await client.read_status("site")
    assert not session.calls


async def test_site_discovery_requires_master_and_nested_follower_together():
    client, session, _, _ = make_client(
        [Response([{"id": "home"}]), Response({"ess": [{"sysSn": "MASTER", "followers": [{"sysSn": "FOLLOWER"}]}]})],
        saved(),
    )
    assert await client.discover_site() == "home"
    assert all(x[0] == "GET" for x in session.calls)


async def test_one_inverter_or_ambiguous_sites_are_rejected():
    client, _, _, _ = make_client([Response([{"id": "home"}]), Response({"ess": [{"sysSn": "MASTER"}]})], saved())
    with pytest.raises(PortalError, match="both"):
        await client.discover_site()
    both = {"ess": [{"sysSn": "MASTER", "followers": [{"sysSn": "FOLLOWER"}]}]}
    client, _, _, _ = make_client([Response([{"id": "a"}, {"id": "b"}]), Response(both), Response(both)], saved())
    with pytest.raises(PortalError, match="multiple"):
        await client.discover_site()


async def test_invalid_site_identifier_never_becomes_a_path():
    client, session, _, _ = make_client([], saved())
    with pytest.raises(PortalError):
        await client.read_status("../charge-control")
    assert not session.calls


async def test_invalid_json_and_oversized_body_have_sanitized_errors():
    response = Response({"power": {}})
    response.content.body = b"private response contents"
    client, _, _, _ = make_client([response], saved())
    with pytest.raises(PortalError, match="response") as err:
        await client.read_status("site")
    assert "private" not in str(err.value)
    client, _, _, _ = make_client([Response({"large": "x" * 300_000})], saved())
    with pytest.raises(PortalError, match="large"):
        await client.read_status("site")


async def test_http_200_error_envelope_is_not_accepted_as_status():
    client, _, _, _ = make_client([Response({"code": 500, "message": "private"})], saved())
    with pytest.raises(PortalError, match="status response"):
        await client.read_status("site")


@pytest.mark.parametrize(
    "endpoint", ["https://au.alphaess.com", "https://au.alphaess.com/", "https://au.alphaess.com/api"]
)
async def test_login_accepts_both_previously_supported_region_bases(endpoint):
    client, session, _, _ = make_client(
        [Response({"endPoint": endpoint}), Response(token()), Response({"power": {"soc": 50}})]
    )
    await client.read_status("site")
    assert session.calls[1][1] == endpoint.rstrip("/") + "/users-center/sessions"
    assert session.calls[2][1] == endpoint.rstrip("/") + "/internal/v1/sites/site/real-status"


async def test_successful_created_login_response_is_accepted():
    client, _, _, _ = make_client(
        [
            Response({"endPoint": "https://au.alphaess.com/api"}),
            Response(token(), status=201),
            Response({"power": {"soc": 50}}),
        ]
    )
    assert (await client.read_status("site"))["power"]["soc"] == 50


async def test_failure_stage_distinguishes_login_from_site_discovery():
    client, _, _, _ = make_client([Response({"endPoint": "https://au.alphaess.com"}), Response({}, status=401)])
    with pytest.raises(PortalError):
        await client.discover_site()
    assert client.stage == "password login"
    client, _, _, _ = make_client([Response({}, status=503)], saved())
    with pytest.raises(PortalError):
        await client.discover_site()
    assert client.stage == "site list"


@pytest.mark.parametrize(
    "payload",
    [
        {"strategy": "Charge", "power": 500, "duration": 5, "targetSoc": 100},
        {"strategy": "Discharge", "power": 500, "duration": 5, "targetSoc": 10},
        {"strategy": "Standby"},
    ],
)
async def test_native_controls_accept_empty_response_and_use_only_charge_control(payload):
    response = Response({}, status=204)
    response.content.body = b""
    client, session, _, _ = make_client([response], saved())
    await client.send_control("site", payload)
    assert session.calls[0][0] == "POST"
    assert session.calls[0][1].endswith("/internal/v1/sites/site/charge-control")
    assert session.calls[0][2]["json"] == payload


async def test_native_control_transport_timeout_is_ambiguous_and_never_replayed():
    client, session, _, _ = make_client([], saved())

    def timeout(*args, **kwargs):
        session.calls.append((args, kwargs))
        raise TimeoutError()

    session.request = timeout
    with pytest.raises(PortalError) as err:
        await client.send_control("site", {"strategy": "Charge", "power": 500, "duration": 5, "targetSoc": 100})
    assert err.value.unknown and len(session.calls) == 1


async def test_native_controls_reject_extra_fields_without_http():
    client, session, _, _ = make_client([], saved())
    with pytest.raises(ValueError):
        await client.send_control("site", {"strategy": "Standby", "unexpected": True})
    assert not session.calls


def test_normalization_is_allowlisted_and_never_returns_account_identifiers():
    value = normalize_status(
        {
            "status": "Normal",
            "power": {
                "soc": 26.8,
                "battery": -464,
                "grid": 2018,
                "load": 1554,
                "solar": 0,
                "observedAt": "2026-12-16T10:19:12Z",
                "dispatching": True,
                "dispatch": {
                    "source": "IMMEDIATE_CHARGE",
                    "dispatchAction": "Charge",
                    "powerLimitKw": 0.5,
                    "dispatcherName": "private@example.invalid",
                },
            },
        }
    )
    assert value["soc"] == 26.8 and value["battery_w"] == -464
    assert value["dispatch_action"] == "Charge" and value["dispatch_power_limit_kw"] == 0.5
    assert "private" not in str(value)
    assert normalize_status({"power": {"soc": float("nan"), "observedAt": "untrusted"}})["soc"] is None
