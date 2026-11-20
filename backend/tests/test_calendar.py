"""F3023 일정 Tool(로컬 서버 API 툴): 조회·등록, 식별자만 입력, 구현체 교체, Agent의 일출·일정 종합 적합성."""

import pytest

from app import tools
from app.calendar_store import LocalCalendar
from app.raid_store import RaidStore
from tests.conftest import FakeLLM, new_session
from tests.test_agent import MSG, chat, drain, good, world
from tests.test_raids import raid, seoul_routes


@pytest.fixture
def local(tmp_path):
    db = str(tmp_path / "cal.db")
    store = RaidStore(db)
    cal = LocalCalendar(db)
    tools.set_calendar(cal, store)
    return store, cal


def saved_raid(store, **over):
    fields = {"title": "Stranger Things S1", "show_id": 2993, "area": "Seoul", "date": "2026-11-20", "start": "23:00", "episodes": []}
    analysis = {"place": {"lat": 37.57, "lon": 126.98, "tz": "Asia/Seoul"}, "start_at": "2026-11-20T23:00:00+09:00", "finish_at": "2026-11-21T01:37:00+09:00", **over}
    return store.create(fields, analysis)[0]


def test_tools_are_registered_as_local_server_api_tools():
    kinds = {t["name"]: t["kind"] for t in tools.catalog()}
    assert kinds["get_free_busy"] == kinds["create_calendar_event"] == "local"
    assert {k for k, v in kinds.items() if v == "external"} >= {"search_candidates", "get_dawn", "search_places"}


def test_register_reads_title_and_time_from_store_and_only_takes_an_id(local):
    store, cal = local
    r = saved_raid(store)
    res = tools.run_tool("create_calendar_event", raid_id=r["id"])
    assert res["ok"] and res["data"]["summary"] == "Stranger Things S1" and res["data"]["start"] == "2026-11-20T23:00:00+09:00"
    assert res["data"]["created"] is True and res["data"]["event_id"].startswith("local-")
    again = tools.run_tool("create_calendar_event", raid_id=r["id"])
    assert again["data"]["created"] is False and again["data"]["event_id"] == res["data"]["event_id"]        # 같은 Raid 는 한 번만
    # 제목·시각을 인자로 넘기려 하면 규격 위반이다 (모델이 값을 지어내지 못한다)
    assert tools.run_tool("create_calendar_event", raid_id=r["id"], summary="가짜 제목")["error"]["code"] == "UPSTREAM"


@pytest.mark.parametrize("raid_id,code", [(999, "NOT_FOUND"), ("1", "BAD_ARGUMENT"), (True, "BAD_ARGUMENT"), (None, "BAD_ARGUMENT")])
def test_register_failures_are_failure_responses_not_exceptions(local, raid_id, code):
    assert tools.run_tool("create_calendar_event", raid_id=raid_id)["error"]["code"] == code


def test_register_does_not_fill_missing_times(local):
    store, _ = local
    r = saved_raid(store)
    store._db.execute("UPDATE raids SET data=json_set(data,'$.analysis.start_at',NULL) WHERE id=?", (r["id"],))
    store._db.commit()
    assert tools.run_tool("create_calendar_event", raid_id=r["id"])["error"]["code"] == "BAD_ARGUMENT"


def test_free_busy_uses_the_local_calendar_day_of_the_city(local):
    store, _ = local
    tools.run_tool("create_calendar_event", raid_id=saved_raid(store)["id"])
    seoul_20 = tools.run_tool("get_free_busy", date="2026-11-20", tz="Asia/Seoul")["data"]["busy"]
    seoul_21 = tools.run_tool("get_free_busy", date="2026-11-21", tz="Asia/Seoul")["data"]["busy"]
    assert len(seoul_20) == len(seoul_21) == 1 and seoul_20 == seoul_21                  # 자정을 넘긴 일정은 두 날 모두에 보인다
    assert tools.run_tool("get_free_busy", date="2026-11-22", tz="Asia/Seoul")["data"]["busy"] == []
    assert tools.run_tool("get_free_busy", date="2026-11-19", tz="UTC")["data"]["busy"] == []   # UTC 로 보면 11/19 에는 일정이 없다 (23:00+09 = 14:00Z)
    assert len(tools.run_tool("get_free_busy", date="2026-11-20", tz="UTC")["data"]["busy"]) == 1


@pytest.mark.parametrize("args", [{"date": "2026-13-01", "tz": "UTC"}, {"date": "soon", "tz": "UTC"}, {"date": "2026-11-20", "tz": "Mars/Base"}])
def test_free_busy_rejects_bad_input(local, args):
    assert tools.run_tool("get_free_busy", **args)["error"]["code"] == "BAD_ARGUMENT"


def test_provider_failure_is_a_failure_not_an_empty_calendar(local):
    store, _ = local

    class Broken:
        def busy(self, day, tz):
            raise ConnectionError("down")

        def insert(self, *a):
            raise ConnectionError("down")

    tools.set_calendar(Broken(), store)
    assert tools.run_tool("get_free_busy", date="2026-11-20", tz="UTC")["error"]["code"] == "UPSTREAM"
    assert tools.run_tool("create_calendar_event", raid_id=saved_raid(store)["id"])["error"]["code"] == "UPSTREAM"


def test_swapping_the_provider_keeps_the_tool_input_and_output_shape(local):
    """구현체를 바꿔도(여기서는 메모리 구현) Tool 의 입력과 출력 모양은 그대로다."""
    store, cal = local
    saved_raid(store)

    class Memory:
        def __init__(self):
            self.rows = []

        def busy(self, day, tz):
            return [{"start": "2026-11-20T23:00:00+09:00", "end": "2026-11-21T01:37:00+09:00", "summary": "x"}]

        def insert(self, summary, start, end, raid_id):
            return {"event_id": "mem-1", "created": True}

    shapes = []
    for provider in (cal, Memory()):
        tools.set_calendar(provider, store)
        c = tools.run_tool("create_calendar_event", raid_id=1)
        b = tools.run_tool("get_free_busy", date="2026-11-20", tz="Asia/Seoul")
        shapes.append((sorted(b["data"]), sorted(b["data"]["busy"][0]), sorted(c["data"])))
    assert shapes[0] == shapes[1]


def test_calendar_api_requires_owner_and_takes_only_raid_id(agent_client, fake_http):
    fake_http(*seoul_routes())
    client = agent_client(FakeLLM([good()]))
    created = client.post("/api/raids", json=raid(), headers=new_session(client)).json()
    event = client.post("/api/calendar/events", json={"raid_id": created["id"]})
    assert event.status_code == 201 and event.json()["summary"] == "Stranger Things S1" and event.json()["created"] is True
    busy = client.get("/api/calendar/busy", params={"date": "2026-11-20", "tz": "Asia/Seoul"}).json()
    assert len(busy["busy"]) == 1 and busy["busy"][0]["summary"] == "Stranger Things S1"
    assert client.post("/api/calendar/events", json={"raid_id": 9999}).status_code == 404
    assert client.post("/api/calendar/events", json={"raid_id": "x"}).status_code == 422
    anon = type(client)(client.app)
    assert anon.get("/api/calendar/busy", params={"date": "2026-11-20"}).status_code == 401
    assert anon.post("/api/calendar/events", json={"raid_id": 1}).status_code == 401


def test_agent_marks_schedule_conflict_unsuitable_and_keeps_dawn_verdict(agent_client, fake_http, events):
    fake_http(*world())
    client = agent_client(FakeLLM([good()]))
    base = chat(client, MSG)
    assert base["result"]["card"]["schedule"] == {"checked": True, "reason": None, "conflicts": []}
    assert base["result"]["card"]["suitability"] == "SUCCESS"
    assert "일정과 시간이 겹쳐요" not in base["result"]["text"]

    # 같은 시간대에 일정을 하나 등록해 둔다 (로컬 저장소)
    other = type(client)(client.app)
    created = client.post("/api/raids", json=raid(title="약속 있는 밤", start="23:30"), headers=new_session(client)).json()
    assert client.post("/api/calendar/events", json={"raid_id": created["id"]}).status_code == 201
    drain(client)

    run = chat(client, MSG)
    card = run["result"]["card"]
    assert card["verdict"] == base["result"]["card"]["verdict"] == "SUCCESS"                      # 판정은 그대로
    assert card["schedule"]["checked"] is True and card["schedule"]["conflicts"][0]["summary"] == "약속 있는 밤"
    assert card["suitability"] == "FAILED"
    assert "이미 등록된 일정과 시간이 겹쳐요: 약속 있는 밤" in run["result"]["text"]
    assert "적합하지 않아요" in run["result"]["text"]
    assert not any(f["rule"] == "unplanned_tool_call" for f in run["inspection"]["findings"])    # 계획된 Tool 이므로 계획 외 호출이 아니다


def test_schedule_lookup_failure_is_reported_as_unchecked_and_does_not_block(agent_client, fake_http):
    fake_http(*world())
    client = agent_client(FakeLLM([good()]))

    class Broken:
        def busy(self, day, tz):
            raise ConnectionError("down")

        def insert(self, *a):
            raise ConnectionError("down")

    tools.set_calendar(Broken(), client.app.state.raid_store)
    run = chat(client, MSG)
    assert run["status"] == "completed" and run["result"]["card"]["verdict"] == "SUCCESS"
    assert run["result"]["card"]["suitability"] is None
    assert run["result"]["card"]["schedule"]["checked"] is False and "확인하지 못했어요" in run["result"]["text"]


def test_no_schedule_check_without_a_start_time(agent_client, fake_http, events):
    fake_http(*world())
    run = chat(agent_client(FakeLLM([good(start=(None, None))])), "Stranger Things season 1 episodes 1-3 in Seoul on 2026-11-20")
    assert run["result"]["card"]["verdict"] is None and run["result"]["card"]["schedule"] is None
    assert "get_free_busy" not in [e["source"] for e in events if e["event"] == "tool.call"]


def test_event_on_the_same_day_but_not_overlapping_is_not_a_conflict(agent_client, fake_http):
    fake_http(*world(), *seoul_routes())
    client = agent_client(FakeLLM([good()]))
    afternoon = client.post("/api/raids", json=raid(title="낮 약속", start="14:00"), headers=new_session(client)).json()   # 14:00~16:37
    assert client.post("/api/calendar/events", json={"raid_id": afternoon["id"]}).status_code == 201
    assert len(client.get("/api/calendar/busy", params={"date": "2026-11-20", "tz": "Asia/Seoul"}).json()["busy"]) == 1   # 그날 일정은 있지만
    run = chat(client, MSG)                                                                                                # 23:00~01:37 과는 겹치지 않는다
    assert run["result"]["card"]["schedule"] == {"checked": True, "reason": None, "conflicts": []}
