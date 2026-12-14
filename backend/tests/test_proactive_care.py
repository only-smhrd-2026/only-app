"""수다, 검사 활동, 주간 이야기 사이의 돌봄 흐름을 확인한다."""

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select

from app.ai import llm
from app.config import now_kst, today_kst
from app.db import SessionLocal
from app.models import CareDay, FamilyRoom, TalkSession
from app.services import care, weekly, weekly_report
from scripts.demo_data import fill_care_demo
from tests.conftest import setup_elder
from tests.test_care_loop import _talk
from tests.test_mood_signal import _say


def _chat(client, offer=None):
    body = {"kind": "CHAT", "session_id": str(uuid.uuid4())}
    if offer:
        body["activity_offer"] = offer
    out = client.post("/api/elder/sessions", json=body)
    assert out.status_code == 201, out.text
    return out.json()


def _check(client, kind, answers):
    response = client.post("/api/elder/mood-check", json={"kind": kind, "answers": answers})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize(
    ("kind", "answers", "activity", "topic"),
    [
        ("UCLA3", [2, 2, 2], "CHAT", "LONELY"),
        ("GAD7", [2] * 7, "FEELINGS", "MOOD"),
        ("PHQ9", [2, 2, 0, 0, 1, 0, 0, 0, 0], "MEMORIES", "INTEREST"),
        ("SMCQ", [1] * 14, "ALBUM", "MOOD"),
        ("GAD7", [0] * 7, None, None),
    ],
)
def test_same_day_check_updates_existing_plan(client, kind, answers, activity, topic):
    room = setup_elder(client)["room_id"]
    with SessionLocal() as db:
        assert care.plan(db, room).topic is None
        db.commit()
    saved = _check(client, kind, answers)
    assert saved.get("activity") == activity
    out = _chat(client, saved.get("activity_offer"))
    with SessionLocal() as db:
        row = db.scalar(select(CareDay).where(CareDay.room_id == room))
        first = db.get(TalkSession, uuid.UUID(out["session_id"])).turns[0]
        assert row.topic == topic
        assert first.get("care") == topic
        assert "total" not in saved and "level" not in saved
    duplicate = _chat(client)
    with SessionLocal() as db:
        assert "care" not in db.get(TalkSession, uuid.UUID(duplicate["session_id"])).turns[0]


def test_response_is_linked_and_not_overwritten_by_check(client, monkeypatch):
    room = setup_elder(client)["room_id"]
    _talk(room, 1, "혼자 있으니 쓸쓸해")
    real = llm.call_json

    def answer(name, data, schema):
        if name == "chat_buddy" and data.get("care_answer"):
            return schema(text="말씀해 주셔서 고마워요.", signal="LOW", care_reaction="SAME")
        return real(name, data, schema)

    monkeypatch.setattr(llm, "call_json", answer)
    out = _chat(client)
    _say(client, out["session_id"], "오늘도 혼자라 여전히 쓸쓸해")
    _check(client, "GAD7", [2] * 7)
    with SessionLocal() as db:
        row = db.scalar(select(CareDay).where(CareDay.room_id == room))
        assert (row.topic, row.reaction) == ("LONELY", "SAME")
        assert row.asked_at is not None
        log = weekly_report._did(db, room, today_kst(), {}, False)
        assert any("안부를 여쭸어요" in event["text"] for event in log)
        assert not any("오늘도 혼자라" in event["text"] for event in log)


@pytest.mark.parametrize("outcome", ["refusal", "private", "participated", "failure", "stop"])
def test_activity_requires_response_evidence(client, monkeypatch, outcome):
    room = setup_elder(client)["room_id"]
    saved = _check(client, "GAD7", [2] * 7)
    real = llm.call_json

    def answer(name, data, schema):
        if name == "chat_buddy" and data.get("care_answer"):
            if outcome == "failure":
                raise llm.LlmError("test")
            return schema(
                text="네, 말씀해 주셔서 고마워요.",
                private=outcome == "private",
                signal="STOP" if outcome == "stop" else "NONE",
                activity_participated=outcome in ("participated", "private"),
                care_reaction="OK" if outcome in ("participated", "private") else None,
            )
        return real(name, data, schema)

    monkeypatch.setattr(llm, "call_json", answer)
    # 다른 대화가 먼저 있어도 제안한 활동을 했다고 세지 않는다.
    out = _chat(client, saved["activity_offer"])
    with SessionLocal() as db:
        assert {state for _, _, state in weekly_report.activities(db, room, today_kst())} == {"OFFER", "SELECT"}
    said = "오늘은 차분하게 지냈어" if outcome in ("participated", "private") else "그 얘기는 안 할래"
    _say(client, out["session_id"], said)
    with SessionLocal() as db:
        row = db.scalar(select(CareDay).where(CareDay.room_id == room))
        states = {state for _, _, state in weekly_report.activities(db, room, today_kst())}
        assert ("DONE" in states) == (outcome == "participated")
        assert row.reaction == ("OK" if outcome == "participated" else None)
        if outcome == "private":
            assert states == {"OFFER"}


def test_urgent_item_precedes_activity(client):
    setup_elder(client)
    out = _check(client, "PHQ9", [2] * 9)
    assert out["help_call"]
    assert "activity" not in out
    assert "activity" not in _check(client, "GAD7", [2] * 7)


def test_opening_failure_leaves_question_available(client, monkeypatch):
    room = setup_elder(client)["room_id"]
    _talk(room, 1)
    real = llm.call_json

    def fail(name, data, schema):
        if name == "chat_buddy" and data.get("care_opening"):
            raise llm.LlmError("test")
        return real(name, data, schema)

    monkeypatch.setattr(llm, "call_json", fail)
    _chat(client)
    with SessionLocal() as db:
        row = db.scalar(select(CareDay).where(CareDay.room_id == room))
        assert row.topic == "SLEEP" and row.asked_at is None
    monkeypatch.setattr(llm, "call_json", real)
    _chat(client)
    with SessionLocal() as db:
        assert db.scalar(select(CareDay).where(CareDay.room_id == room)).asked_at is not None


@pytest.mark.parametrize("scenario", ["lonely", "worry", "low", "usual"])
def test_demo_only_writes_in_explicit_demo_room(client, scenario):
    room = setup_elder(client)["room_id"]
    now = now_kst()
    with SessionLocal() as db:
        with pytest.raises(ValueError, match="전용 방"):
            fill_care_demo(db, room, now, scenario)
        db.get(FamilyRoom, room).elder_name = "돌봄시연"
        db.commit()
        assert fill_care_demo(db, room, now, scenario) == {"sessions": 1}
        assert fill_care_demo(db, room, now, scenario) == {"sessions": 0}
        week = weekly.window(now)[2]
        statuses = {state for _, _, state in weekly_report.activities(db, room, week)}
        assert statuses == (set() if scenario == "usual" else {"OFFER", "SELECT", "DONE"})


def test_concurrent_chat_openings_only_ask_once(client):
    room = setup_elder(client)["room_id"]
    _check(client, "UCLA3", [2, 2, 2])
    with ThreadPoolExecutor(max_workers=2) as executor:
        ids = list(executor.map(lambda _: _chat(client)["session_id"], range(2)))
    with SessionLocal() as db:
        asked = sum(bool(db.get(TalkSession, uuid.UUID(sid)).turns[0].get("care")) for sid in ids)
        assert asked == 1
        assert db.scalar(select(CareDay).where(CareDay.room_id == room)).asked_at


def test_album_offer_requires_a_photo_and_conversation(client):
    elder = setup_elder(client)
    saved = _check(client, "SMCQ", [1] * 14)
    body = {"kind": "ALBUM", "activity_offer": saved["activity_offer"]}
    empty = client.post("/api/elder/sessions", json={**body, "session_id": str(uuid.uuid4())})
    with SessionLocal() as db:
        assert {state for _, _, state in weekly_report.activities(db, elder["room_id"], today_kst())} == {"OFFER"}
    assert empty.status_code == 201
    sid = str(uuid.uuid4())
    actual = client.post(
        "/api/elder/sessions",
        json={**body, "session_id": sid, "photo_id": elder["photo_ids"][0]},
    )
    assert actual.status_code == 201
    with SessionLocal() as db:
        states = {state for _, _, state in weekly_report.activities(db, elder["room_id"], today_kst())}
        assert states == {"OFFER", "SELECT"}
    _say(client, sid, "마당에서 가족과 같이 꽃을 심었어요")
    with SessionLocal() as db:
        states = {state for _, _, state in weekly_report.activities(db, elder["room_id"], today_kst())}
        assert states == {"OFFER", "SELECT", "DONE"}
        # 가족에게는 함께한 결과 한 줄만 — 제안·선택 줄은 보이지 않는다 (12/3)
        did = weekly_report._did(db, elder["room_id"], today_kst(), {}, False)
        log = [e["text"] for e in did if e.get("care_event")]
        assert log == ["사진 보며 이야기를 나눴어요"]
