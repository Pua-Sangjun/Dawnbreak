"""이벤트에는 자격 증명이 남지 않는다 (키 값 출력·로그 기록 금지)."""

from app.events import REDACTED, EventBus, redact
from app.logging_agent import LoggingAgent


def test_secret_keys_are_masked_at_any_depth():
    payload = {"api_key": "abc123", "GMS_API_KEY": "zzz", "headers": {"Authorization": "Bearer abc.def", "Accept": "json"},
               "items": [{"token": "t1", "name": "ok"}], "password": "pw", "X-Owner-Token": "o", "count": 3, "area": "Seoul"}
    out = redact(payload)
    assert out["api_key"] == out["GMS_API_KEY"] == out["password"] == out["X-Owner-Token"] == REDACTED
    assert out["headers"] == {"Authorization": REDACTED, "Accept": "json"}
    assert out["items"] == [{"token": REDACTED, "name": "ok"}]
    assert (out["count"], out["area"]) == (3, "Seoul")                       # 자격 증명이 아닌 값은 그대로


def test_credential_shaped_values_are_masked_even_under_innocent_keys():
    out = redact({"note": "called with Bearer abcdef123456 and sk-abcdefghijklmnopqrstuv1234", "short": "sk-123"})
    assert "abcdef123456" not in out["note"] and "sk-abcdefghijklmnopqrstuv1234" not in out["note"]
    assert out["note"].startswith("called with Bearer ") and out["short"] == "sk-123"   # 짧은 일반 문자열은 건드리지 않는다


def test_published_events_and_stored_rows_are_masked():
    bus, agent = EventBus(), LoggingAgent(":memory:")
    bus.subscribe(agent.on_event)
    msg = bus.publish("llm.call", source="gms", message="auth Bearer topsecrettoken99", api_key="SECRET-KEY-VALUE", args={"token": "T", "q": "hi"})
    assert msg["payload"] == {"api_key": REDACTED, "args": {"token": REDACTED, "q": "hi"}}
    assert "topsecrettoken99" not in msg["message"]
    stored = agent._db.execute("SELECT message, payload FROM events").fetchone()
    assert "SECRET-KEY-VALUE" not in stored["payload"] and "topsecrettoken99" not in stored["message"]


def test_redaction_leaves_non_container_values_alone():
    assert redact(None) is None and redact(5) == 5 and redact(True) is True and redact("plain") == "plain"
