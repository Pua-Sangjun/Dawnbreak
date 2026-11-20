from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.judge import CAUTION_MIN, is_daytime_start, judge

KST = ZoneInfo("Asia/Seoul")
NY = ZoneInfo("America/New_York")


def dt(text):
    return datetime.fromisoformat(text)


def eps(*runtimes):
    return [{"season": 1, "number": i + 1, "name": f"E{i + 1}", "runtime": r} for i, r in enumerate(runtimes)]


def data(result):
    assert result["ok"], result
    return result["data"]


def test_success_across_midnight():
    # 23:00 시작, 49+56+52=157분 → 다음 날 01:37 종료, 일출 07:17:38 까지 5시간 넘게 남는다
    r = data(judge(eps(49, 56, 52), dt("2026-11-21T07:17:38+09:00"), dt("2026-11-20T23:00:00+09:00"), tz=KST))
    assert r["total_runtime_min"] == 157
    assert r["finish_at"] == "2026-11-21T01:37:00+09:00"
    assert r["verdict"] == "SUCCESS"
    assert r["buffer_min"] == 340
    assert r["time_to_sunrise_min"] == 497


def test_verdict_boundaries():
    start = dt("2026-11-20T23:00:00+09:00")

    def verdict(buffer_min, extra_seconds=0):
        sunrise = start + timedelta(minutes=100 + buffer_min, seconds=extra_seconds)
        return data(judge(eps(100), sunrise, start, tz=KST))

    assert verdict(CAUTION_MIN)["verdict"] == "SUCCESS"       # 정확히 30분 남으면 여유 있음
    assert verdict(CAUTION_MIN - 1)["verdict"] == "CAUTION"
    assert verdict(0)["verdict"] == "CAUTION"                 # 정확히 일출에 끝나는 것은 아직 가능
    assert verdict(0, extra_seconds=-30)["verdict"] == "FAILED"  # 30초라도 넘으면 실패
    over = verdict(-45)
    assert over["verdict"] == "FAILED" and over["buffer_min"] == -45


def test_dst_fall_back_is_computed_in_utc():
    # 2026-11-01 02:00 에 뉴욕은 시계가 1시간 되돌아간다. 23:00 EDT + 4시간 = 02:00 EST(벽시계 03:00 아님)
    start = datetime(2026, 10, 31, 23, 0, tzinfo=NY)
    r = data(judge(eps(60, 60, 60, 60), dt("2026-11-01T06:26:24-05:00"), start, tz=NY))
    assert r["finish_at"] == "2026-11-01T02:00:00-05:00"
    assert r["buffer_min"] == 266  # 02:00 EST → 06:26:24 EST


def test_dst_spring_forward_is_computed_in_utc():
    # 2027-03-14 02:00 에 뉴욕은 시계가 1시간 건너뛴다. 00:30 EST + 3시간 = 04:30 EDT(벽시계 03:30 아님)
    start = datetime(2027, 3, 14, 0, 30, tzinfo=NY)
    r = data(judge(eps(180), dt("2027-03-14T07:09:33-04:00"), start, tz=NY))
    assert r["finish_at"] == "2027-03-14T04:30:00-04:00"


def test_no_start_gives_reverse_calculation_only():
    r = data(judge(eps(49, 56, 52), dt("2026-11-21T07:17:38+09:00"), tz=KST))
    assert r["verdict"] is None and r["finish_at"] is None and r["buffer_min"] is None
    assert r["latest_start_at"] == "2026-11-21T04:40:38+09:00"          # 일출 - 157분
    assert r["safe_start_at"] == "2026-11-21T04:10:38+09:00"            # 거기서 CAUTION 경계 30분 더


def test_changing_episodes_changes_result():
    sunrise, start = dt("2026-11-21T07:17:38+09:00"), dt("2026-11-21T04:00:00+09:00")
    one = data(judge(eps(100), sunrise, start, tz=KST))
    two = data(judge(eps(100, 100), sunrise, start, tz=KST))
    assert (one["verdict"], two["verdict"]) == ("SUCCESS", "FAILED")
    assert two["total_runtime_min"] == 200


def test_no_episodes():
    r = judge([], dt("2026-11-21T07:00:00+09:00"), dt("2026-11-20T23:00:00+09:00"))
    assert r == {"ok": False, "error": {"code": "NO_EPISODES", "message": "선택된 에피소드가 없습니다."}}


def test_invalid_runtimes_are_excluded_not_invented():
    sunrise, start = dt("2026-11-21T07:00:00+09:00"), dt("2026-11-20T23:00:00+09:00")
    r = data(judge(eps(50, None, 0, -5, "50", True, 30), sunrise, start, tz=KST))
    assert r["total_runtime_min"] == 80 and r["episode_count"] == 2
    assert [e["number"] for e in r["excluded"]] == [2, 3, 4, 5, 6]
    assert all(e["reason"] == "NO_RUNTIME" for e in r["excluded"])


def test_all_runtimes_missing():
    r = judge(eps(None, None), dt("2026-11-21T07:00:00+09:00"), dt("2026-11-20T23:00:00+09:00"))
    assert r["error"]["code"] == "NO_RUNTIME"


def test_naive_datetimes_are_rejected():
    naive = datetime(2026, 11, 20, 23, 0)
    aware = dt("2026-11-21T07:00:00+09:00")
    assert judge(eps(50), aware, naive)["error"]["code"] == "BAD_ARGUMENT"
    assert judge(eps(50), naive)["error"]["code"] == "BAD_ARGUMENT"


def test_daytime_start():
    sunrise, sunset = dt("2026-11-20T07:16:35+09:00"), dt("2026-11-20T17:18:16+09:00")
    assert is_daytime_start(dt("2026-11-20T12:00:00+09:00"), sunrise, sunset)
    assert not is_daytime_start(dt("2026-11-20T23:00:00+09:00"), sunrise, sunset)
    assert not is_daytime_start(dt("2026-11-20T05:00:00+09:00"), sunrise, sunset)
    assert not is_daytime_start(dt("2026-11-20T12:00:00+09:00"), None, None)  # 일출 정보가 없으면 경고하지 않는다


def test_timezone_of_output_follows_tz_argument():
    start_utc = datetime(2026, 11, 20, 14, 0, tzinfo=timezone.utc)  # 서울 23:00
    r = data(judge(eps(60), dt("2026-11-21T07:17:38+09:00"), start_utc, tz=KST))
    assert r["start_at"] == "2026-11-20T23:00:00+09:00"


# ---- timeline (회차별 시작·종료) ----

def test_timeline_is_sequential_and_skips_excluded():
    episodes = [{"season": 1, "number": 1, "name": "A", "runtime": 50}, {"season": 1, "number": 2, "name": "B", "runtime": None},
                {"season": 1, "number": 3, "name": "C", "runtime": 40}]
    r = data(judge(episodes, dt("2026-11-21T07:17:38+09:00"), dt("2026-11-20T23:00:00+09:00"), tz=KST))
    assert [(t["number"], t["start_at"], t["end_at"]) for t in r["timeline"]] == [
        (1, "2026-11-20T23:00:00+09:00", "2026-11-20T23:50:00+09:00"),
        (3, "2026-11-20T23:50:00+09:00", "2026-11-21T00:30:00+09:00")]      # 값 없는 2화는 타임라인에 넣지 않는다
    assert r["timeline"][-1]["end_at"] == r["finish_at"]


def test_timeline_follows_utc_across_dst():
    start = datetime(2026, 10, 31, 23, 0, tzinfo=NY)
    r = data(judge(eps(120, 120), dt("2026-11-01T06:26:24-05:00"), start, tz=NY))
    # 23:00 EDT + 2시간 = 01:00 EDT, 거기서 2시간 더 = 02:00 EST (벽시계로 더하면 03:00 이 되는 자리)
    assert [t["end_at"] for t in r["timeline"]] == ["2026-11-01T01:00:00-04:00", "2026-11-01T02:00:00-05:00"]


def test_timeline_is_empty_without_a_start():
    assert data(judge(eps(50), dt("2026-11-21T07:00:00+09:00"), tz=KST))["timeline"] == []


# ---- 24시간 이상 레이드 · 낮 시작 정책 ----

def test_marathon_longer_than_a_day_cannot_beat_the_first_sunrise():
    # 정책: 마감은 '시작 이후 첫 일출'이다. 30시간짜리 레이드는 그 일출을 반드시 넘기므로 FAILED 다.
    r = data(judge(eps(*[60] * 30), dt("2026-11-21T07:17:38+09:00"), dt("2026-11-20T23:00:00+09:00"), tz=KST))
    assert r["verdict"] == "FAILED" and r["total_runtime_min"] == 1800
    assert r["buffer_min"] == 497 - 1800 and r["finish_at"] == "2026-11-22T05:00:00+09:00"
    assert r["latest_start_at"] < r["start_at"]            # 일출 전에 끝내려면 이미 시작했어야 했다


def test_daytime_start_is_judged_against_next_morning():
    # 낮 12:00 시작 → 마감은 다음 날 일출(19시간 넘게 남음). 판정은 하되 화면이 DAYTIME_START 로 경고한다.
    r = data(judge(eps(120), dt("2026-11-21T07:17:38+09:00"), dt("2026-11-20T12:00:00+09:00"), tz=KST))
    assert r["verdict"] == "SUCCESS" and r["time_to_sunrise_min"] == 1157
