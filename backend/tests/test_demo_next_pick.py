"""시연 방 오늘 사진 다시 고르기 (scripts.demo_next_pick, 12/16 시연)."""

import uuid

from app.config import now_kst, today_kst
from app.db import SessionLocal
from app.models import DailyPick, TalkSession
from app.services import picks
from scripts.demo_next_pick import next_pick
from tests.conftest import add_photos, make_room, signup


def test_next_pick_new_photo_keeps_talk(client):
    signup(client)
    room_id = make_room(client)["room_id"]
    first_photo, other = add_photos(room_id, 2)
    with SessionLocal() as db:
        db.add(DailyPick(room_id=room_id, pick_date=today_kst(), photo_id=first_photo, status="COMPLETED"))
        db.commit()
        old = picks.today_pick(db, room_id, today_kst())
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

        pick = next_pick(db, room_id)
        assert (pick.photo_id, pick.status) == (other, "PENDING")  # 오늘 이야기한 사진은 빼고
        talk = db.get(TalkSession, sid)
        db.refresh(talk)
        assert talk.pick_id is None  # 대화는 남는다

        assert next_pick(db, room_id, photo_id=first_photo).photo_id == first_photo
