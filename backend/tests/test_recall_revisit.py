"""12/2 오늘 사진 다시 보기 — 끝난 오늘의 한 장 대화를 [더 이야기하기]·[수정하기]로 다시 열고, '지난 회상' 한 주.

- 오늘의 한 장(MEMORY)은 30분이 지나도 다시 연다. 하루 RECALL_MORE_PER_DAY 번.
- [수정하기]는 오늘 대화만. 첫 말은 고정 질문(AI 안 부름), '다 됐어요'면 질문이 남아도 마무리.
- 다시 연 대화가 끝나면 회상 카드 요약을 다시 만든다(지난 날 대화도). 가족 카드에 fixed.
- 지난 날 대화를 다시 열면 사진첩 하루 상한(ALBUM_PER_DAY)을 함께 쓴다.
"""

import uuid
from datetime import datetime, timedelta

from app.ai import coach, memory_card
from app.config import ALBUM_PER_DAY, ALBUM_TURNS, MAX_TURNS, MORE_ROUNDS, MORE_TURNS, now_kst
from app.db import SessionLocal
from app.models import TalkSession
from tests.conftest import setup_elder


def _turn(client, sid, text):
    return client.post(f"/api/elder/sessions/{sid}/turns", json={"text": text, "input_type": "CHIP"}).json()


def _memory_done(client, ctx):
    """오늘의 한 장 대화를 끝까지."""
    sid = str(uuid.uuid4())
    body = {"session_id": sid, "kind": "MEMORY", "pick_id": ctx["pick"]["pick_id"]}
    assert client.post("/api/elder/sessions", json=body).status_code == 201
    for _ in range(MAX_TURNS):
        r = _turn(client, sid, "강릉 바다에 갔었지")
    assert r["state"] == "ENDED", r
    return sid


def _age(sid, days=0, minutes=0):
    """대화를 그만큼 옛날로 — 시작·끝·턴 시각을 모두 민다."""
    gap = timedelta(days=days, minutes=minutes)
    with SessionLocal() as db:
        s = db.get(TalkSession, uuid.UUID(sid))
        s.started_at -= gap
        s.ended_at = s.ended_at - gap if s.ended_at else None
        s.turns = [t | {"created_at": (datetime.fromisoformat(t["created_at"]) - gap).isoformat()} for t in s.turns]
        db.commit()


def _summarize():
    with SessionLocal() as db:
        return memory_card.run_pending(db)


def _summary(sid):
    with SessionLocal() as db:
        return db.get(TalkSession, uuid.UUID(sid)).family_summary


def test_fix_reopens_today_talk_after_hours_and_resummarizes(client):
    ctx = setup_elder(client)
    sid = _memory_done(client, ctx)
    _summarize()
    before = _summary(sid)
    assert before
    _age(sid, minutes=180)  # 3시간 뒤 — 30분 규칙에 걸리지 않는다

    r = client.post(f"/api/elder/sessions/{sid}/more", json={"fix": True})
    assert r.status_code == 200, r.text
    r = r.json()
    assert r["state"] == "CONTINUE" and r["ai"]["text"] == coach.FIX_ASK.text
    assert _summary(sid) == before  # 다시 하는 동안 가족 카드는 앞 요약 그대로
    r = _turn(client, sid, "강릉이 아니라 속초였어")
    assert r["state"] == "CONTINUE"
    r = _turn(client, sid, "다 됐어요")  # 질문이 남아도 마무리
    assert r["state"] == "ENDED" and r["end_reason"] == "COMPLETED"
    assert _summary(sid) is None  # 고친 내용으로 다시 만든다
    _summarize()
    assert _summary(sid)
    with SessionLocal() as db:
        fixes = [t for t in db.get(TalkSession, uuid.UUID(sid)).turns if t.get("fix")]
        assert len(fixes) == 1 and fixes[0]["more"] == MAX_TURNS + 1
    card = client.get(f"/api/memories/{sid}")  # 가족 쪽 — 같은 client 에 가족 쿠키도 있다
    assert card.status_code == 200 and card.json()["fixed"] is True


def test_past_talk_more_only_and_shares_album_limit(client):
    ctx = setup_elder(client)
    sid = _memory_done(client, ctx)
    _age(sid, days=2)

    r = client.post(f"/api/elder/sessions/{sid}/more", json={"fix": True})
    assert r.status_code == 409 and r.json()["code"] == "FIX_NOT_TODAY"
    for n in range(ALBUM_PER_DAY - 1):  # 오늘 사진첩 대화로 한 자리만 남긴다
        body = {"session_id": str(uuid.uuid4()), "kind": "ALBUM", "photo_id": ctx["photo_ids"][n % 3]}
        assert client.post("/api/elder/sessions", json=body).status_code == 201
    r = client.post(f"/api/elder/sessions/{sid}/more")
    assert r.status_code == 200 and r.json()["state"] == "CONTINUE"
    for _ in range(MORE_TURNS):
        r = _turn(client, sid, "칼국수 끓여 먹었지")
    assert r["state"] == "ENDED"
    assert client.post(f"/api/elder/sessions/{sid}/more").status_code == 200  # 오늘 이미 연 대화는 또 연다
    album = {"session_id": str(uuid.uuid4()), "kind": "ALBUM", "photo_id": ctx["photo_ids"][0]}
    r = client.post("/api/elder/sessions", json=album)  # 지난 회상이 사진첩 한 자리를 썼다
    assert r.status_code == 409 and r.json()["code"] == "ALBUM_LIMIT"


def test_album_more_still_two_rounds(client):
    ctx = setup_elder(client)
    sid = str(uuid.uuid4())
    body = {"session_id": sid, "kind": "ALBUM", "photo_id": ctx["photo_ids"][0]}
    assert client.post("/api/elder/sessions", json=body).status_code == 201
    for _ in range(ALBUM_TURNS):
        _turn(client, sid, "바다요")
    for _ in range(MORE_ROUNDS):
        assert client.post(f"/api/elder/sessions/{sid}/more").status_code == 200
        for _ in range(MORE_TURNS):
            _turn(client, sid, "바다요")
    r = client.post(f"/api/elder/sessions/{sid}/more")
    assert r.status_code == 409 and r.json()["code"] == "MORE_LIMIT"
    r = client.post(f"/api/elder/sessions/{sid}/more", json={"fix": True})  # 사진첩은 수정하기 없음
    assert r.status_code == 409


def test_recall_week(client):
    ctx = setup_elder(client)
    sid = _memory_done(client, ctx)
    old = _memory_done(client, ctx)  # 같은 사진으로 한 번 더 — 날을 옮겨 지난 회상으로
    _age(old, days=14)
    today = now_kst().date()
    monday = today - timedelta(days=today.weekday())

    week = client.get("/api/elder/recalls").json()
    assert week["week"] == monday.isoformat() and week["next_week"] is None
    assert [(r["session_id"], r["can_fix"]) for r in week["recalls"]] == [(sid, True)]
    assert week["prev_week"] == (monday - timedelta(days=14)).isoformat()  # 빈 주는 건너뛴다

    past = client.get("/api/elder/recalls", params={"week": week["prev_week"]}).json()
    assert [(r["session_id"], r["can_fix"]) for r in past["recalls"]] == [(old, False)]
    assert past["next_week"] == monday.isoformat()


def test_fix_done_words():
    for text in ("다 됐어요", "아니 없어", "그게 다야", "이제 됐다"):
        assert coach.fix_done(text), text
    for text in ("강릉이 아니라 속초였어", "안 됐어", "그 사진엔 아들이 없어"):
        assert not coach.fix_done(text), text
