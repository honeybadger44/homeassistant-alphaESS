"""Private portal transport with persistent sessions and bounded reads.

Login framing follows funkmaster-dan/ha-alphaess-portal (MIT); independently
implemented with scoped headers, session persistence and two-member matching.
Only native immediate dispatch is writable; no schedules or settings writes.
"""

import asyncio
import base64
import hashlib
import json
import math
import re
import time
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import aiohttp
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

HEADERS = {"Client-End": "Web", "Client-Name": "Portal", "Tenant": "alphaess", "Accept-Language": "en-US"}
REGION = "https://platform.alphaess.com/api/users-center/users/region"
MAX_BODY = 262_144


class PortalError(Exception):
    """Safe to display, never includes server bodies, paths or credentials."""

    def __init__(self, message, *, auth=False, rate=False, unknown=False):
        super().__init__(message)
        self.auth, self.rate = auth, rate
        self.unknown = unknown


def _endpoint(value):
    if not isinstance(value, str):
        raise PortalError("Portal region response is invalid")
    try:
        url = urlsplit(value)
        valid = (
            url.scheme == "https"
            and url.hostname is not None
            and url.hostname.endswith(".alphaess.com")
            and url.port in (None, 443)
            and not url.username
            and not url.password
            and not url.query
            and not url.fragment
            and not url.netloc.endswith(":")
            and url.path.rstrip("/") in ("", "/api")
        )
    except ValueError:
        valid = False
    if not valid:
        raise PortalError("Portal region endpoint is not trusted")
    return value.rstrip("/")


def _site(value):
    if (
        not isinstance(value, (str, int))
        or isinstance(value, bool)
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", str(value))
    ):
        raise PortalError("Portal site identifier is invalid")
    return str(value)


def _number(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None


def _choice(value, choices):
    return value if isinstance(value, str) and value in choices else None


def normalize_status(raw):
    """Allowlisted site-level readings; never return raw dispatch/account fields."""
    power = raw.get("power", {}) if isinstance(raw, dict) else {}
    if not isinstance(power, dict):
        power = {}
    dispatch = power.get("dispatch", {})
    if not isinstance(dispatch, dict):
        dispatch = {}
    observed = None
    try:
        date = datetime.fromisoformat(power.get("observedAt", ""))
        if date.tzinfo is not None:
            observed = date.isoformat()
    except (TypeError, ValueError):
        pass
    soc = _number(power.get("soc"))
    return {
        "status": _choice(raw.get("status"), {"Normal", "Offline", "Fault", "Warning", "Standby"})
        if isinstance(raw, dict)
        else None,
        "observed_at": observed,
        **{
            name: _number(power.get(key))
            for name, key in (("solar_w", "solar"), ("battery_w", "battery"), ("grid_w", "grid"), ("home_w", "load"))
        },
        "soc": soc if soc is not None and 0 <= soc <= 100 else None,
        "dispatching": power.get("dispatching") if type(power.get("dispatching")) is bool else None,
        "dispatch_source": _choice(
            dispatch.get("source"), {"IMMEDIATE_CHARGE", "IMMEDIATE_DISCHARGE", "TIME_BASED_CONTROL", "VPP", "API"}
        ),
        "dispatch_action": _choice(dispatch.get("dispatchAction"), {"Charge", "Discharge", "Standby"}),
        "dispatch_power_limit_kw": _number(dispatch.get("powerLimitKw")),
        "grid_status": _choice(power.get("gridStatus"), {"ON_GRID", "OFF_GRID"}),
    }


def working_mode(raw):
    residential = raw.get("residential", {}) if isinstance(raw, dict) else {}
    if not isinstance(residential, dict):
        return None
    return _choice(
        residential.get("strategy"),
        {
            "SelfConsumption",
            "Self-Consumption",
            "SELF_CONSUMPTION",
            "SelfSufficiency",
            "Self-Sufficiency",
            "TimeBasedControl",
            "TIME_BASED_CONTROL",
            "TimeOfUse",
            "Backup",
            "BackupOnly",
            "PeakShaving",
            "AI",
            "AIMode",
            "Custom",
        },
    )


class PortalClient:
    """One serialized session for reads, authentication and explicit immediate controls."""

    def __init__(
        self,
        session,
        username,
        password,
        master,
        follower,
        *,
        stored=None,
        persist=None,
        clock=time.time,
        sleep=asyncio.sleep,
    ):
        self.session, self.username, self._password = session, username.strip(), password
        self.master, self.follower = master, follower
        self.session_data = dict(stored) if isinstance(stored, dict) else {}
        self.persist, self.clock, self.sleep = persist, clock, sleep
        self._lock = asyncio.Lock()
        self._next_at, self._retry_at = 0, 0
        self.blocked = False
        self.stage = "region discovery"

    async def _json(self, method, url, *, bearer=None, control=False, **kwargs):
        if self.clock() < self._retry_at:
            raise PortalError("Portal rate limit cooldown is active", rate=True)
        if self.clock() < self._next_at:
            await self.sleep(self._next_at - self.clock())
        headers = dict(HEADERS)
        if bearer:
            headers["Authorization"] = "Bearer " + bearer
        try:
            async with self.session.request(
                method, url, headers=headers, allow_redirects=False, timeout=aiohttp.ClientTimeout(total=20), **kwargs
            ) as response:
                if response.status == 429:
                    retry = response.headers.get("Retry-After", "60")
                    try:
                        delay = float(retry)
                    except (TypeError, ValueError):
                        try:
                            delay = parsedate_to_datetime(retry).timestamp() - self.clock()
                        except (TypeError, ValueError, OverflowError):
                            delay = 60
                    self._retry_at = self.clock() + max(60, delay if math.isfinite(delay) else 60)
                    raise PortalError("Portal rate limit cooldown is active", rate=True)
                if response.status in (401, 403):
                    raise PortalError("Portal authentication rejected; reconfigure portal login", auth=True)
                if not 200 <= response.status < 300:
                    raise PortalError(
                        f"Portal request failed (HTTP {response.status})", unknown=control and response.status >= 500
                    )
                body = bytearray()
                while chunk := await response.content.read(16384):
                    body.extend(chunk)
                    if len(body) > MAX_BODY:
                        raise PortalError("Portal response is too large", unknown=control)
                if control and not body:
                    return None
                try:
                    value = json.loads(body)
                except (ValueError, UnicodeError):
                    raise PortalError("Portal response is invalid", unknown=control) from None
                if control:
                    if value is None or value == {}:
                        return None
                    raise PortalError(
                        "Portal control returned an unexpected response; check dispatch state", unknown=True
                    )
                if not isinstance(value, (dict, list)):
                    raise PortalError("Portal response is invalid")
                return value
        except (aiohttp.ClientError, TimeoutError):
            raise PortalError("Portal connection unavailable", unknown=control) from None
        finally:
            # Bounded setup reads may be one second apart. Normal polling is 5 min.
            self._next_at = self.clock() + 1

    async def _save_token(self, endpoint, data):
        if not isinstance(data, dict) or not all(
            isinstance(data.get(k), str) and data[k] for k in ("accessToken", "refreshToken")
        ):
            raise PortalError("Portal authentication response is invalid", auth=True)
        duration = _number(data.get("expiresIn"))
        if duration is None or duration <= 60:
            raise PortalError("Portal authentication expiry is invalid", auth=True)
        stored = {
            "endpoint": endpoint,
            "access_token": data["accessToken"],
            "refresh_token": data["refreshToken"],
            "expires_at": self.clock() + duration - 60,
        }
        if self.persist:
            try:
                await self.persist(dict(stored))
            except Exception:
                raise PortalError("Portal session could not be saved") from None
        self.session_data = stored

    async def _login(self):
        self.stage = "region discovery"
        route = await self._json("GET", REGION, params={"usernameOrEmail": self.username})
        endpoint = _endpoint(route.get("endPoint") if isinstance(route, dict) else None)
        padder = padding.PKCS7(128).padder()
        raw = padder.update(self._password.encode()) + padder.finalize()
        # Required portal protocol encryption; not encryption of HA disk storage.
        encryptor = Cipher(
            algorithms.AES(hashlib.sha256(self.username.encode()).digest()),
            modes.CBC(hashlib.md5(self.username.encode()).digest()),
        ).encryptor()
        encoded = base64.b64encode(encryptor.update(raw) + encryptor.finalize()).decode()
        self.stage = "password login"
        data = await self._json(
            "POST",
            endpoint + "/users-center/sessions",
            json={"type": "password", "email": self.username, "password": encoded},
        )
        await self._save_token(endpoint, data)

    async def _authenticate(self):
        if not self.session_data:
            await self._login()
            return
        stored = self.session_data
        self.stage = "saved session validation"
        endpoint = _endpoint(stored.get("endpoint"))
        if (
            not all(isinstance(stored.get(k), str) and stored[k] for k in ("access_token", "refresh_token"))
            or _number(stored.get("expires_at")) is None
        ):
            raise PortalError("Portal saved session is invalid; reconfigure portal login", auth=True)
        if self.clock() >= stored["expires_at"]:
            self.stage = "session refresh"
            try:
                data = await self._json(
                    "POST", endpoint + "/users-center/sessions/refresh", json={"refreshToken": stored["refresh_token"]}
                )
            except PortalError as err:
                if not err.auth:
                    raise
                await self._login()
            else:
                await self._save_token(endpoint, data)

    async def _read(self, path, *, stage):
        async with self._lock:
            if self.blocked:
                raise PortalError("Portal authentication needs reconfiguration", auth=True)
            try:
                await self._authenticate()
                self.stage = stage
                return await self._json(
                    "GET", self.session_data["endpoint"] + path, bearer=self.session_data["access_token"]
                )
            except PortalError as err:
                if err.auth:
                    self.blocked = True
                raise

    async def discover_site(self):
        sites = await self._read("/internal/v1/sites", stage="site list")
        if not isinstance(sites, list) or len(sites) > 10:
            raise PortalError("Portal site list is invalid or exceeds the personal integration limit")
        matches = []
        for site in sites:
            if not isinstance(site, dict):
                raise PortalError("Portal site list is invalid")
            identity = _site(site.get("id"))
            devices = await self._read(f"/internal/v1/sites/{identity}/devices", stage="device list")
            serials = set()
            units = devices.get("ess", []) if isinstance(devices, dict) else []
            if not isinstance(units, list):
                raise PortalError("Portal device list is invalid")
            for unit in units:
                if not isinstance(unit, dict):
                    continue
                if isinstance(unit.get("sysSn"), str):
                    serials.add(unit["sysSn"])
                followers = unit.get("followers", [])
                if isinstance(followers, list):
                    serials.update(
                        f["sysSn"] for f in followers if isinstance(f, dict) and isinstance(f.get("sysSn"), str)
                    )
            if self.master != self.follower and {self.master, self.follower} <= serials:
                matches.append(identity)
        self.stage = "site matching"
        if not matches:
            raise PortalError("Portal site must contain both configured inverters")
        if len(matches) != 1:
            raise PortalError("Portal account contains multiple matching sites")
        return matches[0]

    async def read_status(self, site):
        value = await self._read(f"/internal/v1/sites/{_site(site)}/real-status", stage="live status")
        if not isinstance(value, dict) or not isinstance(value.get("power"), dict):
            raise PortalError("Portal status response is invalid")
        return value

    async def read_settings(self, site):
        value = await self._read(f"/internal/v1/sites/{_site(site)}/setting", stage="site settings")
        if not isinstance(value, dict):
            raise PortalError("Portal settings response is invalid")
        return value

    async def send_control(self, site, request):
        """One native immediate request; never retries a control POST."""
        from .dispatch import build_request

        identity = _site(site)
        if request != {"strategy": "Standby"}:
            if not isinstance(request, dict) or request.get("strategy") not in ("Charge", "Discharge"):
                raise ValueError("Unsupported portal control")
            expected = build_request(
                request["strategy"].lower(), request.get("power"), request.get("duration"), request.get("targetSoc")
            )
            if request != expected:
                raise ValueError("Unsupported portal control fields")
        async with self._lock:
            if self.blocked:
                raise PortalError("Portal authentication needs reconfiguration", auth=True)
            await self._authenticate()
            self.stage = "immediate control"
            try:
                return await self._json(
                    "POST",
                    self.session_data["endpoint"] + f"/internal/v1/sites/{identity}/charge-control",
                    bearer=self.session_data["access_token"],
                    control=True,
                    json=request,
                )
            except PortalError as err:
                if err.auth:
                    self.blocked = True
                raise
