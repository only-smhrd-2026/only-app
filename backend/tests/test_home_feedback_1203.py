"""12/3 홈 화면 피드백: 마음 체크 9번 알림 출처 표시 · 일기 동무가 지금 때를 안다.

9번 한 번 더 여쭙기는 화면(ELDER_MOOD_002)이 한다 — 서버 기준(9번 0 보다 크면 급한 알림)은 그대로.
"""

from datetime import datetime

from sqlalchemy import select

from app.ai import coach, llm
from app.config import TZ
from app.db import SessionLocal
from app.models import Notification
from tests.conftest import setup_elder


def test_item9_alert_says_it_came_from_mood_check(client):
    room_id = setup_elder(client)["room_id"]
    client.post("/api/elder/mood-check", json={"kind": "PHQ9", "answers": [0] * 8 + [1]})

    alert = client.get(f"/api/rooms/{room_id}/alert").json()
    assert alert["kind"] == "MOOD" and alert["from_check"] is True
    week = client.get(f"/api/rooms/{room_id}/mood-week").json()
    assert week["alerts"][0]["from_check"] is True
    with SessionLocal() as db:
        body = db.scalar(
            select(Notification.body)
            .where(Notification.room_id == room_id, Notification.kind == "MOOD_URGENT")
            .order_by(Notification.notification_id.desc())
        )
    assert "마음 체크" in body and "죽" not in body  # 무엇을 답하셨는지는 없다


def test_check_without_item9_has_no_alert(client):
    room_id = setup_elder(client)["room_id"]
    client.post("/api/elder/mood-check", json={"kind": "PHQ9", "answers": [1] * 8 + [0]})
    assert client.get(f"/api/rooms/{room_id}/alert").json() is None


def test_diary_buddy_gets_time_of_day(monkeypatch):
    seen = {}

    def fake(name, data, schema):
        seen.update(data)
        raise llm.LlmError("x")

    monkeypatch.setattr(llm, "call_json", fake)
    monkeypatch.setattr(coach, "now_kst", lambda: datetime(2026, 12, 3, 9, tzinfo=TZ))
    ctx = coach.CoachContext(elder_name="김", elder_honorific="할머니", photo=None)
    coach.diary_question(ctx, 2)
    assert seen["time_of_day"] == "아침"


def test_risk_talk_after_check_alert_shows_on_the_card(client):
    """12/9 점검 8번: 마음 체크 알림이 열린 채 대화에서도 위급한 말 → 새 알림은 없고(뒤덮기 막기) 카드에 한 줄 더"""
    import uuid

    from app.models import TalkSession, UrgentAlert

    room_id = setup_elder(client)["room_id"]
    client.post("/api/elder/mood-check", json={"kind": "PHQ9", "answers": [0] * 8 + [1]})
    assert client.get(f"/api/rooms/{room_id}/alert").json()["talk_too"] is False
    with SessionLocal() as db:
        db.add(
            TalkSession(session_id=uuid.uuid4(), room_id=room_id, kind="CHAT", input_mode="VOICE", emotion_flag="RISK")
        )
        db.commit()
    alert = client.get(f"/api/rooms/{room_id}/alert").json()
    assert alert["from_check"] is True and alert["talk_too"] is True
    with SessionLocal() as db:
        assert len(db.scalars(select(UrgentAlert).where(UrgentAlert.room_id == room_id)).all()) == 1
