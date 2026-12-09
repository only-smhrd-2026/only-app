"""가족방마다 하루 AI 몫 (D143): 한 방이 다 써도 다른 방·잡담·예약 작업 몫은 남는다."""

from pydantic import BaseModel

from app import security
from app.ai import coach, llm
from app.config import LLM_ROOM_PER_DAY, settings, today_kst


class Out(BaseModel):
    text: str


def test_room_cap_is_per_room(monkeypatch):
    monkeypatch.setattr(settings, "LLM_PROVIDER", "anthropic")
    monkeypatch.setattr(llm, "_anthropic", lambda *a, **kw: (Out(text="네"), 1))
    day = today_kst()
    for key, used in (("llm", 0), ("llm:room1", LLM_ROOM_PER_DAY), ("llm:room2", 0), ("llm_chat:room1", 0)):
        monkeypatch.setitem(security._daily_hits, (key, day), used)  # 1번 방은 회상·일기 몫을 오늘 다 씀

    try:
        coach._call("memory_coach", {}, Out, 1)
        raise AssertionError("1번 방은 고정 문장으로 가야 한다")
    except llm.LlmError:
        pass
    assert coach._call("memory_coach", {}, Out, 2).text == "네"  # 다른 방은 그대로
    assert coach._call("chat_buddy", {}, Out, 1).text == "네"  # 잡담 몫은 따로
    assert llm.ROOM.get() is None  # 부른 뒤 방 표시가 남지 않는다
    assert llm.call_json("weekly_summary", {}, Out).text == "네"  # 방 없는 예약 작업은 전체 몫만
    assert security._daily_hits[("llm", day)] == 2
    assert security._daily_hits[("llm:room2", day)] == 1
