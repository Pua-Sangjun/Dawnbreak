"""외부 HTTP. 예외 문자열은 올리지 않고 상태 코드만 돌려준다.

성공 응답은 잠깐 캐시하고(같은 요청 반복 방지), 호출마다 api.request 이벤트를 발행한다.
"""

import time
from urllib.parse import urlparse

import requests

from .events import bus

UA = "DawnbreakRaid/1.0 (educational; SSAFY AI core project)"
CACHE_TTL_SEC = 600
SLOW_MS = 3000  # 이 이상이면 WARN 으로 기록한다

SOURCES = {
    "api.tvmaze.com": "tvmaze",
    "api.sunrise-sunset.org": "sunrise-sunset",
    "api.open-meteo.com": "open-meteo",
    "photon.komoot.io": "photon",
}


class LiveHttp:
    def __init__(self):
        # shortcut: 프로세스 메모리 캐시, 만료 항목을 지우지 않는다. 장기 운영 시 크기 제한을 둔다.
        self._cache = {}

    def get_json(self, url, params=None):
        key = (url, tuple(sorted((params or {}).items())))
        hit = self._cache.get(key)
        if hit and time.monotonic() - hit[0] < CACHE_TTL_SEC:
            return hit[1]

        started = time.perf_counter()
        result = self._fetch(url, params)
        duration_ms = round((time.perf_counter() - started) * 1000)
        status = result.get("_status", 200) if isinstance(result, dict) else 200
        _emit(url, status, duration_ms)
        if status == 200:
            self._cache[key] = (time.monotonic(), result)
        return result

    def _fetch(self, url, params):
        try:
            response = requests.get(
                url, params=params, headers={"User-Agent": UA, "Accept": "application/json"}, timeout=20)
        except requests.Timeout:
            return {"_status": 598}
        except requests.RequestException:
            return {"_status": 599}
        if response.status_code >= 400:
            return {"_status": response.status_code}
        try:
            return response.json()
        except ValueError:
            return {"_status": 599}


def _emit(url, status, duration_ms):
    parsed = urlparse(url)
    if status >= 500:
        level = "ERROR"
    elif status >= 400 or duration_ms >= SLOW_MS:
        level = "WARN"
    else:
        level = "INFO"
    # 쿼리(좌표·검색어)는 남기지 않고 경로만 남긴다
    bus.publish("api.request", level=level, source=SOURCES.get(parsed.netloc, parsed.netloc),
                message=f"GET {parsed.path} -> {status}", duration_ms=duration_ms,
                status=status, endpoint=parsed.netloc + parsed.path)


http = LiveHttp()


def set_http(client):
    global http
    http = client


def get_json(url, params=None):
    return http.get_json(url, params)
