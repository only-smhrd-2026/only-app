"""시연 방(DEMO_ROOM_IDS)은 가족방 하루 상한 대신 DEMO_CAP 을 쓴다 (12/10). 다른 방은 그대로."""

import uuid

from pydantic import BaseModel

from app import config, security
from app.ai import coach, llm
from app.config import ALBUM_PER_DAY, LLM_ROOM_PER_DAY, settings, today_kst
from tests.conftest import setup_elder


class Out(BaseModel):
    text: str


def test_room_cap_only_for_demo_room(monkeypatch):
    monkeypatch.setattr(config, "DEMO_ROOM_IDS", {7})
    assert config.room_cap(7, 3) == config.DEMO_CAP
    assert config.room_cap(8, 3) == 3
    assert config.room_cap(None, 3) == 3


def test_demo_room_llm_past_room_cap(monkeypatch):
    monkeypatch.setattr(settings, "LLM_PROVIDER", "anthropic")
    monkeypatch.setattr(llm, "_anthropic", lambda *a, **kw: (Out(text="네"), 1))
    monkeypatch.setattr(config, "DEMO_ROOM_IDS", {1})
    day = today_kst()
    for key in ("llm:room1", "llm:room2"):
        monkeypatch.setitem(security._daily_hits, (key, day), LLM_ROOM_PER_DAY)
    monkeypatch.setitem(security._daily_hits, ("llm", day), 0)
    assert coach._call("memory_coach", {}, Out, 1).text == "네"  # 시연 방은 100번을 넘어도
    try:
        coach._call("memory_coach", {}, Out, 2)
        raise AssertionError("다른 방은 그대로 막혀야 한다")
    except llm.LlmError:
        pass


def test_demo_room_album_past_limit(client, monkeypatch):
    ctx = setup_elder(client)
    monkeypatch.setattr(config, "DEMO_ROOM_IDS", {ctx["room_id"]})
    for _ in range(ALBUM_PER_DAY + 1):
        r = client.post(
            "/api/elder/sessions",
            json={"session_id": str(uuid.uuid4()), "kind": "ALBUM", "photo_id": ctx["photo_ids"][0]},
        )
        assert r.status_code == 201, r.text
