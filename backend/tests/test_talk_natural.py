"""11/30 음성 대화 자연스럽게 (D124): 날짜는 그날 첫 회상·사진첩 대화에서만, 생각 문제는 이야기가 쉬어 갈 때 앞당김."""

from datetime import date, timedelta

from app.ai import coach, llm
from app.config import QUIZ_TURN
from tests.conftest import setup_elder
from tests.test_quiz import _answer, _create


def _record(monkeypatch):
    sent = []
    real = llm.call_json

    def call(name, data, schema):
        sent.append((name, data))
        return real(name, data, schema)

    monkeypatch.setattr(llm, "call_json", call)
    return sent


def test_date_only_in_first_talk_of_the_day(client, monkeypatch):
    ctx = setup_elder(client)
    sent = _record(monkeypatch)
    _create(client, ctx)
    _create(client, ctx)
    days = [data["today"] for name, data in sent if name == "memory_coach" and data["turn_no"] == 1]
    assert len(days) == 2
    assert days[0]
    assert days[1] is None


def test_short_answer_brings_quiz_earlier_once(client, question_bank):
    ctx = setup_elder(client)
    sid = _create(client, ctx)
    r = _answer(client, sid, 1, text="응")  # 이야기가 쉬어 감 → 두 번째 질문이 생각 문제
    assert r["turn_no"] == 2
    assert r["ai"]["question_type"] != "RECALL"
    later = [_answer(client, sid, 1, text="응")["ai"]["question_type"] for _ in range(QUIZ_TURN - 2)]
    assert set(later) == {"RECALL"}  # 대화에 한 번만


def test_long_answers_keep_quiz_at_quiz_turn(client, question_bank):
    ctx = setup_elder(client)
    sid = _create(client, ctx)
    assert _answer(client, sid, QUIZ_TURN - 2, text="네, 기억나요")["ai"]["question_type"] == "RECALL"
    assert _answer(client, sid, 1, text="네, 기억나요")["ai"]["question_type"] != "RECALL"


def test_day_say_changes_by_date_and_names_the_weekday():
    days = [date(2026, 11, 30) + timedelta(days=n) for n in range(4)]
    said = [coach.day_say(d) for d in days]
    assert len(set(s.split()[0] for s in said)) > 1  # 날마다 말투가 바뀐다
    assert all(f"{coach.WEEKDAYS[d.weekday()]}요일" in s for d, s in zip(days, said, strict=True))
    assert coach.day_say(days[0]) == said[0]  # 같은 날에는 같다
