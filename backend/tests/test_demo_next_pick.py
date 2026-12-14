"""시연 방 오늘 사진 다시 고르기 (picks.demo_next·설정 화면 [오늘 사진 다시], 12/16 시연)."""

import uuid

from app.config import now_kst, today_kst
from app.db import SessionLocal
from app.models import DailyPick, TalkSession
from app.routers import elder
from app.services import picks
from tests.conftest import add_photos, make_room, setup_elder, signup


def test_demo_next_new_photo_keeps_talk(client):
    signup(client)
    room_id = make_room(client)["room_id"]
    first_photo, other = add_photos(room_id, 2)
    today = today_kst()
    with SessionLocal() as db:
        db.add(DailyPick(room_id=room_id, pick_date=today, photo_id=first_photo, status="COMPLETED"))
        db.commit()
        old = picks.today_pick(db, room_id, today)
        sid = uuid.uuid4()
        db.add(
            TalkSession(
                session_id=sid,
                room_id=room_id,
                kind="MEMORY",
                pick_id=old.pick_id,
                photo_id=first_photo,
                input_mode="VOICE",
                started_at=now_kst(),
                turns=[],
            )
        )
        db.commit()

        pick = picks.demo_next(db, room_id, today)
        assert (pick.photo_id, pick.status) == (other, "PENDING")  # 오늘 이야기한 사진은 빼고
        talk = db.get(TalkSession, sid)
        db.refresh(talk)
        assert talk.pick_id is None  # 대화는 남는다

        assert picks.demo_next(db, room_id, today, first_photo).photo_id == first_photo


def test_button_only_in_demo_room(client, monkeypatch):
    room = setup_elder(client)
    assert client.get("/api/elder/home").json()["settings"]["demo"] is False
    assert client.post("/api/elder/demo/next-pick").status_code == 404  # 다른 방은 없는 것처럼

    monkeypatch.setattr(elder, "DEMO_ROOM_IDS", {room["room_id"]})
    assert client.get("/api/elder/home").json()["settings"]["demo"] is True
    with SessionLocal() as db:
        db.get(DailyPick, room["pick"]["pick_id"]).status = "COMPLETED"
        db.commit()
    assert client.post("/api/elder/demo/next-pick").status_code == 200
    assert client.get("/api/elder/home").json()["today_pick"]["status"] == "PENDING"
