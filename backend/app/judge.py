"""레이드 판정 (F3008). 입력 시각은 모두 시간대가 있는(aware) datetime 이다 — 시간 문자열은 받지 않는다.

계산은 전부 UTC 로 바꿔서 한다. ZoneInfo 가 붙은 datetime 에 timedelta 를 더하면 벽시계 시각만 더해져
일광절약시간 전환일에 한 시간씩 틀리고, 같은 tzinfo 끼리의 비교도 벽시계 기준이 되기 때문이다.

판정(SUCCESS/CAUTION/FAILED)은 코드만으로 정한다. 날씨는 이 계산에 들어오지 않는다.
"""

from datetime import timedelta, timezone

from .tools import fail, ok

UTC = timezone.utc
CAUTION_MIN = 30  # 일출까지 남는 여유가 이보다 작으면 CAUTION


def _runtime(episode):
    value = episode.get("runtime")
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return None


def _is_aware(value):
    return value.tzinfo is not None and value.utcoffset() is not None


def _shift(dt_utc, minutes, tz):
    return (dt_utc + timedelta(minutes=minutes)).astimezone(tz).isoformat()


def judge(episodes, sunrise_at, start_at=None, caution_min=CAUTION_MIN, tz=None):
    """episodes: [{season, number, name, runtime(분)}]. start_at 이 없으면 시작 가능 최종 시각만 역산한다."""
    if not _is_aware(sunrise_at) or (start_at is not None and not _is_aware(start_at)):
        return fail("BAD_ARGUMENT", "시각에는 시간대가 있어야 합니다.")
    if not episodes:
        return fail("NO_EPISODES", "선택된 에피소드가 없습니다.")

    valid, excluded = [], []
    for episode in episodes:
        minutes = _runtime(episode)
        if minutes is None:
            excluded.append({"season": episode.get("season"), "number": episode.get("number"),
                             "name": episode.get("name"), "reason": "NO_RUNTIME"})
        else:
            valid.append((episode, minutes))
    if not valid:
        return fail("NO_RUNTIME", "러닝타임이 확인되는 에피소드가 없어 판단하지 않습니다.")

    tz = tz or sunrise_at.tzinfo
    sunrise = sunrise_at.astimezone(UTC)
    total = sum(minutes for _, minutes in valid)
    latest_start = sunrise - timedelta(minutes=total)

    data = {
        "total_runtime_min": total,
        "episode_count": len(valid),
        "excluded": excluded,
        "caution_min": caution_min,
        "sunrise_at": sunrise.astimezone(tz).isoformat(),
        # 이 시각 이전에 시작해야 끝낼 수 있다 / 여유(CAUTION 경계)까지 확보하려면 이 시각 이전
        "latest_start_at": latest_start.astimezone(tz).isoformat(),
        "safe_start_at": (latest_start - timedelta(minutes=caution_min)).astimezone(tz).isoformat(),
        "start_at": None, "finish_at": None, "time_to_sunrise_min": None, "buffer_min": None,
        "verdict": None, "timeline": [],
    }
    if start_at is None:
        return ok(data)

    start = start_at.astimezone(UTC)
    finish = start + timedelta(minutes=total)
    buffer = sunrise - finish
    if buffer < timedelta(0):
        verdict = "FAILED"
    elif buffer < timedelta(minutes=caution_min):
        verdict = "CAUTION"
    else:
        verdict = "SUCCESS"
    # 에피소드를 받은 순서대로 이어 붙인 회차별 시작·종료. 화면이 판정 계산을 다시 하지 않게 서버가 준다.
    cursor, timeline = start, []
    for episode, minutes in valid:
        end = cursor + timedelta(minutes=minutes)
        timeline.append({"season": episode.get("season"), "number": episode.get("number"),
                         "name": episode.get("name"), "runtime": minutes,
                         "start_at": cursor.astimezone(tz).isoformat(), "end_at": end.astimezone(tz).isoformat()})
        cursor = end
    data.update({
        "timeline": timeline,
        "start_at": start.astimezone(tz).isoformat(),
        "finish_at": finish.astimezone(tz).isoformat(),
        "time_to_sunrise_min": int((sunrise - start).total_seconds() // 60),
        "buffer_min": int(buffer.total_seconds() // 60),  # 음수면 일출을 넘긴 만큼
        "verdict": verdict,
    })
    return ok(data)


def is_daytime_start(start_at, day_sunrise_at, day_sunset_at):
    """시작 시각이 그날 일출과 일몰 사이(낮)인지. 낮에 시작하는 '밤샘 레이드'는 드물어 경고만 한다."""
    if day_sunrise_at is None or day_sunset_at is None:
        return False
    return day_sunrise_at.astimezone(UTC) <= start_at.astimezone(UTC) < day_sunset_at.astimezone(UTC)
