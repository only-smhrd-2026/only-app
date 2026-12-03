"""12/2 심심이에게 묻기 (D134) — 답·버튼, 여쭤보기 맡기기, 계획에 넣기(저장·합침·가중), 하루 상한, 답 검사(mock)."""

import uuid

import pytest
from pydantic import ValidationError

from app import security
from app.ai.schemas import WeeklyChat
from app.db import SessionLocal
from app.models import Photo, WeeklySummary
from app.services import picks, weekly, weekly_chat
from tests.conftest import signup
from tests.test_weekly import NOW, _at
from tests.test_weekly_report import _room


@pytest.fixture(autouse=True)
def _fresh():
    security._daily_hits.clear()
    weekly_chat.drafts.clear()


def _week(client) -> tuple[int, str]:
    room_id = _room(client)
    with SessionLocal() as db:
        weekly.build(db, room_id, NOW)
    return room_id, client.get(f"/api/rooms/{room_id}/weekly").json()["week_start"]


def _ask(client, room_id, week, message, history=()):
    return client.post(
        f"/api/rooms/{room_id}/weekly/chat", json={"week_start": week, "message": message, "history": list(history)}
    )


def _photo(room_id, caption):
    with SessionLocal() as db:
        db.add(
            Photo(
                room_id=room_id,
                upload_batch_id=uuid.uuid4(),
                object_key=f"rooms/{room_id}/x/{uuid.uuid4()}.jpg",
                source="FAMILY",
                caption=caption,
                uploaded_at=_at(10),
            )
        )
        db.commit()


def test_answer_counts_down_and_keeps_only_known_sources(client):
    room_id, week = _week(client)
    r = _ask(client, room_id, week, "어머니 요즘 어떠셔?", [{"who": "가족", "text": "안녕"}])
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["kind"], body["action"], body["left"]) == ("ANSWER", None, 9)
    assert set(body["sources"]) <= set(weekly_chat.PARTS) | {
        "급한 알림", "못 받은 급한 알림", "마음 체크", "속상·쓸쓸한 날", "기분 좋았던 날", "같은 걱정",
        "대화한 날", "말씀 길이", "대화 중 멈춤", "소식 들으심", "가족 소식", "사진 없는 이야기",
    }  # fmt: skip


def test_unknown_gives_ask_button_and_only_that_question_is_accepted(client):
    room_id, week = _week(client)
    body = _ask(client, room_id, week, "엄마가 김장은 하신대?").json()
    assert body["kind"] == "UNKNOWN"
    question = body["action"]["question"]
    assert body["action"]["kind"] == "ASK" and question.endswith("?")
    asks = f"/api/rooms/{room_id}/weekly/asks"
    assert client.post(asks, json={"week_start": week, "question": "아무 질문이나?"}).status_code == 404
    assert client.post(asks, json={"week_start": week, "question": question}).status_code == 201


def test_alert_question_is_not_asked_to_elder(client):
    """12/3 실서버 — 급한 알림 내용을 물으면 어르신께 '받으신 급한 알림' 여쭤보기가 나왔다. 알림 화면·전화로 돌린다."""
    room_id, week = _week(client)
    body = _ask(client, room_id, week, "급한 알림은 무슨 일이었어?").json()
    assert (body["action"], body["text"]) == (None, weekly_chat.ALERT_TEXT)
    body = _ask(client, room_id, week, "엄마 무릎 아프시대?").json()  # 몸 이야기도 되묻지 않는다
    assert body["action"] is None


def test_request_saves_plan_merges_and_weights_photo(client):
    room_id, week = _week(client)
    _photo(room_id, "바다에서 찍은 사진")
    body = _ask(client, room_id, week, "바다 이야기 더 해 줘").json()
    assert body["kind"] == "REQUEST"
    assert body["action"]["kind"] == "PLAN" and body["action"]["topic"] == "바다"
    reqs = f"/api/rooms/{room_id}/weekly/requests"
    assert client.post(reqs, json={"topic": "산"}).status_code == 404  # 앞 답이 내놓은 낱말만
    assert client.post(reqs, json={"topic": "바다"}).status_code == 201
    _ask(client, room_id, week, "바다 이야기 더 해 줘")
    assert client.post(reqs, json={"topic": "바다"}).status_code == 201  # 같은 사람이 또 넣어도 한 줄
    with SessionLocal() as db:
        saved = db.query(WeeklySummary).filter_by(room_id=room_id).one().report["requests"]
        assert [r["topic"] for r in saved] == ["바다"] and len(saved[0]["user_ids"]) == 1
        assert len(picks.requested(db, room_id)) == 1
    plan = client.get(f"/api/rooms/{room_id}/weekly").json()["report"]["plan"]
    assert [(p["kind"], p["text"]) for p in plan] == [("FAMILY", "바다 사진 더 자주 고르기")]


def test_request_without_photo_offers_upload_and_cannot_be_saved(client):
    room_id, week = _week(client)
    body = _ask(client, room_id, week, "손주 이야기 더 해 줘").json()
    assert body["action"]["kind"] == "UPLOAD"
    assert client.post(f"/api/rooms/{room_id}/weekly/requests", json={"topic": "손주"}).status_code == 404


def test_daily_limit_and_members_only(client):
    room_id, week = _week(client)
    for _ in range(10):
        assert _ask(client, room_id, week, "어때?").status_code == 200
    r = _ask(client, room_id, week, "어때?")
    assert (r.status_code, r.json()["code"]) == (429, "CHAT_LIMIT")
    signup(client, "other@haru.local")  # 다른 사람으로 로그인 — 남의 방은 없는 것처럼
    assert _ask(client, room_id, week, "어때?").status_code == 404


@pytest.mark.parametrize(
    "out",
    [
        {"kind": "ANSWER", "text": "다음 대화에서 여쭤볼게요."},  # 약속은 코드만
        {"kind": "ANSWER", "text": "할머니는 요즘 조금 지치신 것 같아요."},  # 짐작 (12/3 실서버)
        {"kind": "ANSWER", "text": "확인이 늦어서 저희가 살펴보고 있어요."},  # 하지 않는 일
        {"kind": "ANSWER", "text": "할머니 안부 한 번 여쭤봐야겠어요."},  # 다짐
        {"kind": "ANSWER", "text": "치매는 아니에요."},  # 금지어
        {"kind": "UNKNOWN", "text": "그런 말씀은 없으셨어요."},  # 여쭐 질문 없음
        {"kind": "UNKNOWN", "text": "없으셨어요.", "ask": "김장 하세요"},  # 물음표 없음
        {"kind": "REQUEST", "text": "알겠어요."},  # 낱말 없음
    ],
)
def test_answer_rules_reject(out):
    with pytest.raises(ValidationError):
        WeeklyChat.model_validate(out)
