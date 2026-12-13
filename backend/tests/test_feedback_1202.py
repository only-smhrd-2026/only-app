"""12/2 팀원 실사용 피드백 — 잡담 작별 인사 뒤 끝내기, 같은 첫마디 되풀이면 한 번 더 부르기."""

import uuid

from app.ai import coach, llm
from app.ai.schemas import ChatTurn
from tests.conftest import setup_elder


def _start(client):
    sid = str(uuid.uuid4())
    client.post("/api/elder/sessions", json={"session_id": sid, "kind": "CHAT"})
    return sid


def _say(client, sid, text):
    return client.post(f"/api/elder/sessions/{sid}/turns", json={"text": text, "input_type": "TEXT"}).json()


def test_farewell_words():
    assert coach.is_farewell("네, 편하게 쉬세요. 나중에 또 심심하시면 불러주세요.")
    assert coach.is_farewell("오늘 즐거웠어요. 안녕히 주무세요.")
    assert coach.is_farewell("네, 좋아요. 또 궁금하신 거 있으시면 언제든 물어봐 주세요!")
    assert not coach.is_farewell("심심하시면 불러 주세요. 오늘 점심은 뭐 드셨어요?")  # 질문이 있으면 이어 가는 말
    assert not coach.is_farewell("시장에 다녀오셨군요.")
    assert not coach.is_farewell("괜찮아요, 천천히 말씀해 주세요.")  # 이어 가자는 말


def test_repeats_first_sentence():
    turns = [{"speaker": "AI", "text": "네, 할머니! 즐거운 오후 되세요."}, {"speaker": "ELDER", "text": "알겠어"}]
    assert coach.repeats("네, 할머니! 편하게 쉬세요.", turns)
    assert not coach.repeats("편하게 쉬세요.", turns)
    assert not coach.repeats("네, 할머니!", [])  # 앞 말이 없으면 되풀이가 아님


def test_chat_ends_when_sim_says_goodbye(client, monkeypatch):
    """모델이 STOP 을 안 내도 작별 인사를 했으면 대화가 끝난다 — '알겠어'에 또 작별 인사를 하지 않게."""
    setup_elder(client)
    sid = _start(client)
    monkeypatch.setattr(
        llm, "call_json", lambda *a, **kw: ChatTurn(text="네, 편하게 쉬세요. 나중에 또 불러 주세요.", face="hello")
    )
    r = _say(client, sid, "어 그래, 알겠어")
    assert r["state"] == "ENDED" and r["end_reason"] == "COMPLETED"


def test_chat_asks_again_when_same_opening(client, monkeypatch):
    setup_elder(client)
    sid = _start(client)
    answers = iter(
        ["시장에 다녀오셨군요. 뭐 사 오셨어요?", "시장에 다녀오셨군요. 날씨는요?", "사과를 사셨군요! 맛있었어요?"]
    )
    calls = []

    def fake(*a, **kw):
        calls.append(1)
        return ChatTurn(text=next(answers), face="joy")

    monkeypatch.setattr(llm, "call_json", fake)
    assert _say(client, sid, "시장 갔다 왔어")["ai"]["text"].startswith("시장에")
    n = len(calls)
    r = _say(client, sid, "사과 샀어")
    # 같은 첫마디 → 한 번 더. 앞 말이 '다녀오셨군요'라 이번 '군요'는 '네요'로 (12/9 점검 7번)
    assert r["ai"]["text"] == "사과를 사셨네요! 맛있었어요?" and len(calls) == n + 2


def test_gunyo_does_not_repeat():
    """'~군요'가 이어지지 않게 (12/9 점검 7번): 앞 말에 있으면 이번 말은 전부 '네요', 없으면 두 번째부터"""
    from app.ai.coach import vary_gunyo

    prev = [{"speaker": "AI", "text": "영감님이랑 가셨군요. 뭐 드셨어요?"}, {"speaker": "ELDER", "text": "엿"}]
    assert vary_gunyo("엿을 좋아하셨군요. 또 뭐가 있었어요?", prev) == "엿을 좋아하셨네요. 또 뭐가 있었어요?"
    assert vary_gunyo("장터 가시는군요.", prev) == "장터 가시네요."
    assert vary_gunyo("무릎이 불편하시군요. 바다 사진이군요.", []) == "무릎이 불편하시군요. 바다 사진이네요."
    assert vary_gunyo("그렇군요. 어디셨어요?", []) == "그렇군요. 어디셨어요?"


def test_kin_honor_asks_again(client, monkeypatch):
    """가족 호칭에 '분'을 붙인 말이면 한 번 다시 부른다 (12/13 실측 — 공통 규칙만으로는 50턴에 3번 남음)."""
    assert coach.KIN_HONOR.search("큰아들분이랑 다녀오셨군요.") and coach.KIN_HONOR.search("며느리분도 바쁘셨네요.")
    assert not coach.KIN_HONOR.search("따님이랑 다녀오셨네요. 아드님은요?")  # 바꿔 부른 높임말은 그대로
    setup_elder(client)
    sid = _start(client)
    answers = iter(["큰아들분이 오시는군요. 뭐 해 드릴 거예요?", "큰아들이 오는군요. 뭐 해 드릴 거예요?"])
    monkeypatch.setattr(llm, "call_json", lambda *a, **kw: ChatTurn(text=next(answers), face="joy"))
    assert _say(client, sid, "큰아들이 저녁에 온대")["ai"]["text"].startswith("큰아들이")
