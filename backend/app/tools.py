"""외부 API 툴. 예외는 밖으로 나가지 않고 ok/error 로 돌아온다.

필수 셋은 후보(search_candidates), 상세(get_show_details, get_show_runtime), 보조(get_dawn)다.
get_night_weather 는 표시용 날씨 툴이며 레이드 계산에는 쓰이지 않는다.
"""

import time
from datetime import date, datetime, timedelta, timezone
from math import asin, cos, radians, sin, sqrt
from zoneinfo import ZoneInfo

from .clock import today
from .events import bus
from .http_client import get_json

TVMAZE = "https://api.tvmaze.com"
SUNRISE = "https://api.sunrise-sunset.org/v2"  # v1(/json)은 시간대 이름을 주지 않아 v2 를 쓴다
PHOTON = "https://photon.komoot.io/api/"
METEO = "https://api.open-meteo.com/v1/forecast"


def ok(data):
    return {"ok": True, "data": data}


def fail(code, message):
    return {"ok": False, "error": {"code": code, "message": message}}


def _status_fail(payload, empty_message):
    code = (payload or {}).get("_status")
    if code == 404:
        return fail("NO_RESULT", empty_message)
    if code == 429:
        return fail("UPSTREAM", "호출이 몰려 이번 조회를 건너뜁니다.")
    return fail("UPSTREAM", "외부 정보를 가져오지 못했습니다.")


def _bad_date(value):
    if value is None:
        return None
    try:
        date.fromisoformat(value)
    except ValueError:
        return fail("BAD_ARGUMENT", "날짜는 YYYY-MM-DD 형식이어야 합니다.")
    return None


def _km(a, b):
    lon1, lat1 = a
    lon2, lat2 = b
    dlon, dlat = radians(lon2 - lon1), radians(lat2 - lat1)
    x = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return 2 * 6371 * asin(sqrt(x))


def geocode(area):
    if not area or not str(area).strip():
        return fail("BAD_ARGUMENT", "도시 이름이 비어 있습니다.")
    payload = get_json(PHOTON, {"q": area, "limit": 5, "lang": "en"})
    if not payload or payload.get("_status"):
        return _status_fail(payload, "그 도시를 찾지 못했습니다.")
    features = payload.get("features") or []
    if not features:
        return fail("NO_RESULT", "그 도시를 찾지 못했습니다.")
    korea = []
    for feature in features:
        props = feature.get("properties") or {}
        country = props.get("country") or ""
        if country in ("대한민국", "South Korea", "Korea"):
            korea.append(feature)
    pool = korea or features
    # 같은 이름이 주(state)와 도시로 함께 나오면 도시를 우선한다 ("New York" = 도시). 동명 도시끼리는 아래에서 거른다.
    pool = [f for f in pool if (f.get("properties") or {}).get("type") in ("city", "town")] or pool
    if len(pool) >= 2:
        c0 = pool[0]["geometry"]["coordinates"]
        c1 = pool[1]["geometry"]["coordinates"]
        name0 = (pool[0].get("properties") or {}).get("name")
        name1 = (pool[1].get("properties") or {}).get("name")
        if name0 and name0 == name1 and _km(c0, c1) > 80:
            return fail("AMBIGUOUS", "같은 이름이 멀리 떨어진 곳에 여러 개라 도시를 특정하지 못했습니다.")
    chosen = pool[0]
    lon, lat = chosen["geometry"]["coordinates"]
    props = chosen.get("properties") or {}
    label = props.get("name") or props.get("city") or area
    return ok({"area": area, "resolved_name": label, "lat": lat, "lon": lon,
               "country": props.get("country") or ""})


def search_candidates(query=None, date=None, country="US"):
    """작품 이름이 있으면 제목으로, 없으면 그 날짜 편성에서 후보를 고를 때 부른다."""
    bad = _bad_date(date)
    if bad:
        return bad
    if query:
        payload = get_json(f"{TVMAZE}/search/shows", {"q": query})
        if isinstance(payload, dict):
            return _status_fail(payload, "그 이름으로 찾은 작품이 없습니다.")
        shows = []
        for row in payload[:5]:
            show = row.get("show") or {}
            if show.get("id") and show.get("name"):
                shows.append({"show_id": show["id"], "title": show["name"],
                              "season": None, "number": None, "episode_name": None,
                              "premiered": show.get("premiered"), "genres": show.get("genres") or [],
                              "average_runtime": show.get("averageRuntime"),
                              "image": (show.get("image") or {}).get("medium")})
        if not shows:
            return fail("NO_RESULT", "그 이름으로 찾은 작품이 없습니다.")
        return ok({"mode": "title", "query": query, "requested_date": date,
                   "actual_date": None, "estimated": False, "country": None,
                   "shows": shows})

    requested = date or today().isoformat()
    actual = requested
    estimated = False
    country = country or "US"
    payload = get_json(f"{TVMAZE}/schedule", {"country": country, "date": requested})
    if isinstance(payload, dict) and payload.get("_status"):
        return _status_fail(payload, "그 날짜의 편성이 비어 있습니다.")
    if not payload and requested != today().isoformat():
        actual = today().isoformat()
        estimated = True
        payload = get_json(f"{TVMAZE}/schedule", {"country": country, "date": actual})
        if isinstance(payload, dict) and payload.get("_status"):
            return _status_fail(payload, "그 날짜의 편성이 비어 있습니다.")
    shows = _schedule_rows(payload or [])
    if not shows:
        return fail("NO_RESULT", "그 날짜의 편성이 비어 있습니다.")
    return ok({"mode": "schedule", "query": None, "requested_date": requested,
               "actual_date": actual, "estimated": estimated, "country": country,
               "shows": shows[:12]})


def _schedule_rows(payload):
    rows = []
    for item in payload:
        show = item.get("show") or (item.get("_embedded") or {}).get("show") or {}
        if not show.get("id") or not show.get("name"):
            continue
        rows.append({"show_id": show["id"], "title": show["name"],
                     "season": item.get("season"), "number": item.get("number"),
                     "episode_name": item.get("name")})
    return rows


def get_show_details(show_id):
    """작품 상세와 시즌 목록이 필요할 때 부른다. average_runtime 은 표시용이며 계산에는 쓰지 않는다."""
    try:
        show_id = int(show_id)
    except (TypeError, ValueError):
        return fail("BAD_ARGUMENT", "작품 id는 숫자여야 합니다.")
    show = get_json(f"{TVMAZE}/shows/{show_id}")
    if not isinstance(show, dict) or show.get("_status") or not show.get("name"):
        return _status_fail(show if isinstance(show, dict) else None, "그 작품의 상세 정보가 없습니다.")
    seasons = get_json(f"{TVMAZE}/shows/{show_id}/seasons")
    if not isinstance(seasons, list):
        return _status_fail(seasons, "시즌 정보를 가져오지 못했습니다.")
    rows = [{"season": s["number"], "episode_count": s.get("episodeOrder"), "premiere_date": s.get("premiereDate")}
            for s in seasons if isinstance(s, dict) and isinstance(s.get("number"), int)]
    return ok({"show_id": show_id, "title": show["name"], "genres": show.get("genres") or [],
               "status": show.get("status"), "premiered": show.get("premiered"),
               "average_runtime": show.get("averageRuntime"),
               "rating": (show.get("rating") or {}).get("average"),
               "image": (show.get("image") or {}).get("medium"), "url": show.get("url"),
               "seasons": rows, "source": "tvmaze.com"})


def get_show_runtime(show_id, season=1, number=None):
    """후보 id를 받은 뒤, 일출 전에 끝나는지 계산하려고 회차 러닝타임이 필요할 때 부른다."""
    try:
        show_id = int(show_id)
        season = int(season)
    except (TypeError, ValueError):
        return fail("BAD_ARGUMENT", "작품 id와 시즌은 숫자여야 합니다.")
    if number is not None:
        try:
            number = int(number)
        except (TypeError, ValueError):
            return fail("BAD_ARGUMENT", "회차 번호는 숫자여야 합니다.")
    show = get_json(f"{TVMAZE}/shows/{show_id}")
    if not show or show.get("_status"):
        return _status_fail(show, "그 작품의 상세 정보가 없습니다.")
    episodes = get_json(f"{TVMAZE}/shows/{show_id}/episodes")
    if isinstance(episodes, dict) and episodes.get("_status"):
        return _status_fail(episodes, "회차 정보를 가져오지 못했습니다.")
    picked = []
    for episode in episodes or []:
        if episode.get("season") != season:
            continue
        if number is not None and episode.get("number") != number:
            continue
        runtime = episode.get("runtime")
        if runtime is not None:
            try:
                runtime = int(runtime)
            except (TypeError, ValueError):
                runtime = None
        picked.append({"season": season, "number": episode.get("number"),
                       "name": episode.get("name"), "runtime": runtime})
    if not picked:
        return fail("NO_RESULT", "그 시즌(또는 회차)을 찾지 못했습니다.")
    if all(episode["runtime"] is None for episode in picked):
        return fail("NO_RUNTIME", "러닝타임이 비어 있어 이 작품은 판단하지 않습니다.")
    return ok({"show_id": show_id, "title": show.get("name"), "season": season,
               "genres": show.get("genres") or [], "url": show.get("url"),
               "episodes": picked, "scope": "episode" if number is not None else "season"})


def _parse_iso(value):
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _localize(naive, zone):
    """현지 벽시계 시각을 시간대 있는 시각으로 바꾼다. (시각, 모호한가) — 존재하지 않는 시각이면 (None, False)."""
    aware = naive.replace(tzinfo=zone)
    # 일광절약시간 '건너뛰는' 시각은 UTC 로 갔다 와도 같은 벽시계로 돌아오지 않는다
    if aware.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) != naive:
        return None, False
    # '두 번 오는' 시각은 fold=0(먼저 오는 쪽)으로 두고 모호하다고 알린다
    return aware, aware.utcoffset() != naive.replace(tzinfo=zone, fold=1).utcoffset()


def _locate(area, lat, lon):
    """좌표가 이미 있으면 Photon 을 부르지 않고 그대로 쓴다. 없을 때만 도시 이름으로 찾는다."""
    if lat is None or lon is None:
        return geocode(area)
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return fail("BAD_ARGUMENT", "좌표는 숫자여야 합니다.")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return fail("BAD_ARGUMENT", "좌표 범위가 올바르지 않습니다.")
    return ok({"area": area, "resolved_name": area or None, "lat": lat, "lon": lon, "country": ""})


def search_places(query):
    """Commander 가 도시를 고를 때 부른다. 후보를 여럿 주고, 고른 뒤에는 좌표를 재사용해 다시 부르지 않는다."""
    if not query or not str(query).strip():
        return fail("BAD_ARGUMENT", "도시 이름이 비어 있습니다.")
    payload = get_json(PHOTON, {"q": query, "limit": 5, "lang": "en"})  # geocode 와 같은 요청이라 캐시를 공유한다
    if not isinstance(payload, dict) or payload.get("_status"):
        return _status_fail(payload, "그 도시를 찾지 못했습니다.")
    places = []
    for feature in payload.get("features") or []:
        props = feature.get("properties") or {}
        coords = (feature.get("geometry") or {}).get("coordinates")
        if not props.get("name") or not isinstance(coords, list) or len(coords) < 2:
            continue
        places.append({"name": props["name"], "region": props.get("state") or props.get("county") or "",
                       "country": props.get("country") or "", "kind": props.get("type"),
                       "lat": coords[1], "lon": coords[0]})
    places.sort(key=lambda p: p["kind"] not in ("city", "town"))  # 도시를 앞으로 (정렬은 안정적)
    if not places:
        return fail("NO_RESULT", "그 도시를 찾지 못했습니다.")
    return ok({"query": query, "places": places, "source": "photon.komoot.io"})


def _sun_rows(payload):
    """v2 일출 응답을 (tzid, ZoneInfo, [{sunrise, sunset}]) 로 읽는다. 형식이 이상하면 실패로 돌려준다."""
    if not isinstance(payload, dict) or payload.get("_status"):
        return _status_fail(payload, "일출 시각을 가져오지 못했습니다.")
    days, tzid = payload.get("days"), payload.get("tzid")
    if not isinstance(days, list) or not days or not tzid:
        return fail("UPSTREAM", "일출 응답 형식이 올바르지 않습니다.")
    try:
        zone = ZoneInfo(tzid)
    except (KeyError, ValueError):
        return fail("UPSTREAM", "일출 응답의 시간대를 읽지 못했습니다.")
    rows = [{"sunrise": _parse_iso(d.get("sunrise")), "sunset": _parse_iso(d.get("sunset"))}
            for d in days if isinstance(d, dict)]
    return ok((tzid, zone, rows))


def get_next_sunrise(lat, lon, now=None):
    """지금 이후 첫 일출이 필요할 때 부른다(지휘 센터). now 는 시간대 있는 시각이며 없으면 현재 시각이다."""
    located = _locate("", lat, lon)
    if not located["ok"]:
        return located
    spot = located["data"]
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        return fail("BAD_ARGUMENT", "현재 시각에는 시간대가 있어야 합니다.")
    utc_day = now.astimezone(timezone.utc).date()
    # 현지 날짜는 UTC 날짜와 하루까지 다를 수 있어 앞뒤 하루씩 넉넉히 받는다
    payload = get_json(SUNRISE, {"lat": spot["lat"], "lng": spot["lon"],
                                 "date_start": (utc_day - timedelta(days=1)).isoformat(),
                                 "date_end": (utc_day + timedelta(days=1)).isoformat()})
    parsed = _sun_rows(payload)
    if not parsed["ok"]:
        return parsed
    tzid, zone, rows = parsed["data"]
    upcoming = next((r["sunrise"] for r in rows if r["sunrise"] and r["sunrise"] > now), None)
    if upcoming is None:
        return fail("NO_SUNRISE", "다음 일출 시각이 없어(극야·백야 등) 알 수 없습니다.")
    return ok({"lat": spot["lat"], "lon": spot["lon"], "tz": tzid, "now": now.astimezone(zone).isoformat(),
               "sunrise_at": upcoming.isoformat(), "source": "sunrise-sunset.org (v2)"})


def get_dawn(area, date, start, lat=None, lon=None):
    """마감이 일출일 때 부른다. date·start 는 그 도시의 현지 날짜·시각이고, 시작 이후 첫 일출을 돌려준다."""
    bad = _bad_date(date)
    if bad:
        return bad
    try:
        naive = datetime.strptime(f"{date} {start}", "%Y-%m-%d %H:%M")
    except ValueError:
        return fail("BAD_ARGUMENT", "시작 시각은 HH:MM 형식이어야 합니다.")
    place = _locate(area, lat, lon)
    if not place["ok"]:
        return place
    spot = place["data"]
    day = naive.date()
    # 시작 날짜와 다음 날, 이틀치를 한 번에 받는다. 응답 최상위 tzid 가 그 도시의 IANA 시간대다.
    payload = get_json(SUNRISE, {"lat": spot["lat"], "lng": spot["lon"],
                                 "date_start": day.isoformat(),
                                 "date_end": (day + timedelta(days=1)).isoformat()})
    parsed = _sun_rows(payload)
    if not parsed["ok"]:
        return parsed
    tzid, zone, rows = parsed["data"]
    start_at, ambiguous = _localize(naive, zone)
    if start_at is None:
        return fail("BAD_ARGUMENT", "그 지역에서는 일광절약시간 전환 때문에 존재하지 않는 시각입니다.")

    next_sunrise = next((r["sunrise"] for r in rows if r["sunrise"] and r["sunrise"] > start_at), None)
    if next_sunrise is None:
        # 극야·백야처럼 일출이 없는 날은 값을 지어내지 않고 판단하지 않는다
        return fail("NO_SUNRISE", "그 지역·날짜에는 일출 시각이 없어(극야·백야 등) 판단할 수 없습니다.")
    first = rows[0] if rows else {}
    return ok({"area": area, "resolved_name": spot["resolved_name"], "lat": spot["lat"], "lon": spot["lon"],
               "tz": tzid, "start_at": start_at.isoformat(), "start_ambiguous": ambiguous,
               "sunrise_at": next_sunrise.isoformat(),
               "day_sunrise_at": first["sunrise"].isoformat() if first.get("sunrise") else None,
               "day_sunset_at": first["sunset"].isoformat() if first.get("sunset") else None,
               "source": "sunrise-sunset.org (v2)"})


def _weather_label(code):
    """WMO 날씨 코드를 한글 상태로. 모르는 코드는 지어내지 않고 None."""
    if code is None:
        return None
    for upto, label in ((0, "맑음"), (2, "구름 조금"), (3, "흐림"), (48, "안개"), (57, "이슬비"), (67, "비"),
                        (77, "눈"), (82, "소나기"), (86, "눈 소나기"), (99, "뇌우")):
        if code <= upto:
            return label
    return None


def _pick(hourly, name, index):
    values = hourly.get(name)
    if isinstance(values, list) and index < len(values):
        return values[index]
    return None


def get_night_weather(area, date, hour, lat=None, lon=None):
    """그날 밤 날씨를 같이 보여 줄 때 부른다. 표시용이며 러닝타임·일출 계산에는 쓰지 않는다."""
    bad = _bad_date(date)
    if bad:
        return bad
    try:
        hour = int(hour)
    except (TypeError, ValueError):
        return fail("BAD_ARGUMENT", "날씨를 볼 시각(시)이 필요합니다.")
    if hour < 0 or hour > 23:
        return fail("BAD_ARGUMENT", "시각은 0부터 23 사이여야 합니다.")
    place = _locate(area, lat, lon)
    if not place["ok"]:
        return place
    spot = place["data"]
    payload = get_json(METEO, {
        "latitude": spot["lat"], "longitude": spot["lon"],
        "hourly": "temperature_2m,precipitation,precipitation_probability,cloud_cover,weather_code",
        "timezone": "auto", "start_date": date, "end_date": date,
    })
    if isinstance(payload, dict) and payload.get("_status") == 400:
        # 예보 범위(약 2주)를 벗어난 날짜는 400 으로 온다
        return fail("NO_RESULT", "그 날짜는 날씨 예보 범위를 벗어났습니다.")
    if not isinstance(payload, dict) or payload.get("_status"):
        return _status_fail(payload, "날씨를 가져오지 못했습니다.")
    hourly = payload.get("hourly") or {}
    times = hourly.get("time") or []
    stamp = f"{date}T{hour:02d}:00"
    if stamp not in times:
        return fail("NO_RESULT", "그 시각의 날씨 값이 없습니다.")
    index = times.index(stamp)
    precip = _pick(hourly, "precipitation_probability", index)
    code = _pick(hourly, "weather_code", index)
    return ok({"area": area, "resolved_name": spot["resolved_name"], "date": date, "hour": hour,
               "timezone": payload.get("timezone"),
               "temperature_c": _pick(hourly, "temperature_2m", index),
               "precipitation_mm": _pick(hourly, "precipitation", index),
               "precip_probability": precip,
               "cloud_cover_pct": _pick(hourly, "cloud_cover", index),
               "weather_code": code, "condition": _weather_label(code),
               "source": "open-meteo.com"})


# ---- 로컬 서버 API 툴 (F3023): 이 서비스가 가진 일정·Raid 저장소를 감싼다. 외부 API 가 아니라 CalendarProvider 구현체를 부른다 ----

_CAL = {"provider": None, "raids": None}


def set_calendar(provider, raid_store):
    """앱이 시작할 때 일정 구현체(LocalCalendar 등)와 Raid 저장소를 연결한다. 구현체를 바꿔도 Tool 은 그대로다."""
    _CAL.update(provider=provider, raids=raid_store)


def get_free_busy(date, tz="UTC"):
    """그 도시(tz)의 현지 날짜에 이미 잡힌 일정을 조회한다. 일정이 없으면 busy 는 빈 목록이고, 못 읽었으면 실패다 ('비어 있음'이 아니다)."""
    bad = _bad_date(date)
    if bad:
        return bad
    try:
        ZoneInfo(str(tz))
    except Exception:  # noqa: BLE001 — 알 수 없는 시간대 이름
        return fail("BAD_ARGUMENT", "시간대는 Asia/Seoul 같은 IANA 이름이어야 합니다.")
    if _CAL["provider"] is None:
        return fail("UPSTREAM", "일정 저장소가 연결되지 않았습니다.")
    try:
        return ok({"date": date, "tz": tz, "busy": _CAL["provider"].busy(date, tz)})
    except Exception:  # noqa: BLE001 — 구현체 오류(권한·네트워크 등)는 실패 응답으로 바꾼다
        return fail("UPSTREAM", "일정을 읽지 못했습니다.")


def create_calendar_event(raid_id):
    """저장된 Raid 의 식별자 하나만 받는다. 제목과 시각은 모델·호출자가 아니라 저장소(Raid)에서 읽는다."""
    if isinstance(raid_id, bool) or not isinstance(raid_id, int):
        return fail("BAD_ARGUMENT", "Raid id 는 정수여야 합니다.")
    if _CAL["provider"] is None or _CAL["raids"] is None:
        return fail("UPSTREAM", "일정 저장소가 연결되지 않았습니다.")
    raid = _CAL["raids"].get(raid_id)
    if raid is None:
        return fail("NOT_FOUND", f"{raid_id}번 Raid 가 없습니다.")
    analysis = raid["analysis"]
    if not analysis.get("start_at") or not analysis.get("finish_at"):
        return fail("BAD_ARGUMENT", "시작 시각과 종료 시각이 있어야 등록합니다.")  # 빈 값을 채우지 않는다
    try:
        saved = _CAL["provider"].insert(raid["title"], analysis["start_at"], analysis["finish_at"], raid_id)
    except Exception:  # noqa: BLE001
        return fail("UPSTREAM", "일정을 저장하지 못했습니다.")
    return ok({**saved, "raid_id": raid_id, "summary": raid["title"], "start": analysis["start_at"], "end": analysis["finish_at"]})


def _spec(name, kind, description, params):
    return {"name": name, "kind": kind, "description": description,
            "parameters": params, "fn": TOOLS_FN[name]}


TOOLS_FN = {
    "search_candidates": search_candidates,
    "get_show_details": get_show_details,
    "get_show_runtime": get_show_runtime,
    "get_dawn": get_dawn,
    "get_next_sunrise": get_next_sunrise,
    "search_places": search_places,
    "get_night_weather": get_night_weather,
    "get_free_busy": get_free_busy,
    "create_calendar_event": create_calendar_event,
}

TOOLS = {
    "search_candidates": {
        "name": "search_candidates",
        "kind": "external",
        "description": "작품 이름이 있으면 그 제목의 후보를 찾을 때, 이름이 없으면 그 날짜의 편성 후보를 찾을 때 부른다.",
        "parameters": {"query": "str | null", "date": "YYYY-MM-DD | null", "country": "KR | US"},
    },
    "get_show_details": {
        "name": "get_show_details",
        "kind": "external",
        "description": "후보를 골랐고 그 작품의 시즌 구성이나 상세 정보가 필요할 때 부른다.",
        "parameters": {"show_id": "int"},
    },
    "get_show_runtime": {
        "name": "get_show_runtime",
        "kind": "external",
        "description": "후보의 식별자를 받은 뒤, 회차 러닝타임으로 종료 시각을 계산할 때 부른다. 러닝타임이 없으면 값을 만들지 않는다.",
        "parameters": {"show_id": "int", "season": "int", "number": "int | null"},
    },
    "get_dawn": {
        "name": "get_dawn",
        "kind": "external",
        "description": "마감을 일출로 잡았을 때, 시작 시각 이후 그 도시의 첫 일출이 필요할 때 부른다. date·start 는 그 도시의 현지 시각이다.",
        "parameters": {"area": "str", "date": "YYYY-MM-DD (현지)", "start": "HH:MM (현지)"},
    },
    "search_places": {
        "name": "search_places",
        "kind": "external",
        "description": "도시 이름으로 후보 지역(좌표 포함)을 찾을 때 부른다. 좌표를 이미 알면 부르지 않는다.",
        "parameters": {"query": "str"},
    },
    "get_next_sunrise": {
        "name": "get_next_sunrise",
        "kind": "external",
        "description": "좌표가 있고, 지금 이후 첫 일출 시각이 필요할 때 부른다.",
        "parameters": {"lat": "float", "lon": "float"},
    },
    "get_night_weather": {
        "name": "get_night_weather",
        "kind": "external",
        "description": "야외 시청이거나 밤 날씨를 같이 보여 줄 때 부른다. 작품 길이를 날씨로 바꾸지 않는다.",
        "parameters": {"area": "str", "date": "YYYY-MM-DD", "hour": "int"},
    },
}


TOOLS["get_free_busy"] = {
    "name": "get_free_busy", "kind": "local",
    "description": "그 도시의 현지 날짜에 이미 잡힌 일정이 있는지 조회한다. 새 Raid 가 기존 일정과 겹치는지 볼 때 부른다.",
    "parameters": {"date": "YYYY-MM-DD (현지)", "tz": "IANA 시간대 (기본 UTC)"},
}
TOOLS["create_calendar_event"] = {
    "name": "create_calendar_event", "kind": "local",
    "description": "저장된 Raid 를 일정에 등록한다. 입력은 Raid 식별자 하나뿐이고 제목·시각은 저장소에서 읽는다.",
    "parameters": {"raid_id": "int"},
}


def run_tool(name, **args):
    fn = TOOLS_FN.get(name)
    if fn is None:
        return fail("NOT_FOUND", "없는 Tool 입니다.")
    bus.publish("tool.call", source=name, message=f"{name} 호출", args=args)
    started = time.perf_counter()
    try:
        result = fn(**args)
    except Exception as exc:  # 예외 내용은 화면에 보내지 않고 로그에만 남긴다
        bus.publish("tool.error", level="ERROR", source=name, message=type(exc).__name__)
        result = fail("UPSTREAM", "외부 정보를 가져오지 못했습니다.")
    code = None if result["ok"] else result["error"]["code"]
    bus.publish("tool.result", level="INFO" if result["ok"] else "WARN", source=name,
                message=f"{name} -> {'ok' if result['ok'] else code}",
                duration_ms=round((time.perf_counter() - started) * 1000), ok=result["ok"], code=code)
    return result


def catalog():
    return list(TOOLS.values())


if __name__ == "__main__":
    import json
    print(json.dumps(catalog(), ensure_ascii=False, indent=2))
