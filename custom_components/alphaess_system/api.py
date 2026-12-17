"""Official signed Open API only, serialized and paced without write retries.

Derived from the audited personal Open API prototype; field mappings originate
in CharlesGillanders/alphaess-openAPI and homeassistant-alphaESS (MIT).
"""

import asyncio
import hashlib
import json
import math
import time
from email.utils import parsedate_to_datetime
from weakref import WeakKeyDictionary

import aiohttp

BASE = "https://openapi.alphaess.com/api/"
READS = {"getEssList", "getLastPowerData", "getOneDateEnergyBySn", "getTimeChargeBySn"}
_GATES = WeakKeyDictionary()


class ApiError(Exception):
    def __init__(self, message, code=None, unknown=False):
        super().__init__(message)
        self.code, self.unknown = code, unknown


class Gate:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.next_at = 0
        self.blocked = False
        self.denied_serials = set()


class ApiClient:
    def __init__(self, session, app_id, app_secret, *, clock=time.time, sleep=asyncio.sleep):
        self.session, self.app_id, self._secret = session, app_id, app_secret
        self.clock, self.sleep = clock, sleep
        key = hashlib.sha256(app_id.encode()).hexdigest()
        self.gate = _GATES.setdefault(session, {}).setdefault(key, Gate())

    @property
    def next_at(self):
        return self.gate.next_at

    @property
    def blocked(self):
        return self.gate.blocked

    async def call(self, endpoint, params, *, not_after=None):
        write = endpoint == "setTimeChargeBySn"
        if not write and endpoint not in READS:
            raise ApiError("Unsupported endpoint")
        async with self.gate.lock:
            if self.blocked:
                raise ApiError("API credentials or binding require attention", code=6007)
            if params.get("sysSn") in self.gate.denied_serials:
                raise ApiError("This inverter needs its API binding repaired", code=6005)
            delay = self.gate.next_at - self.clock()
            if delay > 0:
                await self.sleep(delay)
            if not_after is not None and self.clock() > not_after:
                raise ApiError("Calculated start time passed while waiting; preview a new action")
            timestamp = str(int(self.clock()))
            headers = {
                "appId": self.app_id,
                "timeStamp": timestamp,
                "sign": hashlib.sha512((self.app_id + self._secret + timestamp).encode()).hexdigest(),
                "Content-Type": "application/json",
            }
            try:
                async with self.session.request(
                    "POST" if write else "GET",
                    BASE + endpoint,
                    headers=headers,
                    allow_redirects=False,
                    timeout=aiohttp.ClientTimeout(total=25),
                    **({"json": params} if write else {"params": params}),
                ) as response:
                    if response.status == 429:
                        retry = response.headers.get("Retry-After", "60")
                        try:
                            seconds = float(retry)
                        except (ValueError, TypeError):
                            try:
                                seconds = parsedate_to_datetime(retry).timestamp() - self.clock()
                            except (ValueError, TypeError, OverflowError, AttributeError):
                                seconds = 60
                        seconds = seconds if math.isfinite(seconds) else 60
                        self.gate.next_at = self.clock() + max(60, seconds)
                        raise ApiError("API rate limit; requests paused", code=6053)
                    if response.status in (401, 403):
                        self.gate.blocked = True
                    if not 200 <= response.status < 300:
                        raise ApiError(f"API HTTP {response.status}", unknown=write)
                    raw = await response.read()
                    if len(raw) > 4_194_304:
                        raise ApiError("Unexpected response size", unknown=write)
                    body = json.loads(raw)
                    if not isinstance(body, dict) or type(body.get("code")) is not int:
                        raise ApiError("Unexpected API envelope", unknown=write)
                    code = body["code"]
                    if code in (6007, 6009, 6010, 6012):
                        self.gate.blocked = True
                    if code in (6002, 6005) and params.get("sysSn"):
                        self.gate.denied_serials.add(params["sysSn"])
                    if code == 6053:
                        self.gate.next_at = self.clock() + 60
                    if code != 200:
                        raise ApiError(f"API rejected request (code {code})", code=code)
                    return {"code": code, "data": body.get("data")}
            except (aiohttp.ClientError, TimeoutError, ValueError, UnicodeError):
                self.gate.next_at = max(self.gate.next_at, self.clock() + 60)
                raise ApiError("Request failed; outcome unknown for writes; not retried", unknown=write) from None
            finally:
                self.gate.next_at = max(self.gate.next_at, self.clock() + 15)
