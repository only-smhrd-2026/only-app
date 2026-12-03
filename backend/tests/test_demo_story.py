"""시연 이야기 넣기: 하루치 기록·위급·주간 줄이 생기고 --reset 으로 다시 넣어도 한 벌만 남는다."""

import io
import json
import sys

from PIL import Image
from sqlalchemy import func, select, update

from app.db import SessionLocal
from app.models import DailyPick, Diary, FamilyRoom, Photo, RoomMember, TalkSession, UrgentAlert, WeeklySummary
from scripts import demo_story
from tests.conftest import make_room, signup

STORY = {
    "elder_name": "순자",
    "room_created": "2026-10-04T19:30",
    "device_connected": "2026-10-04T20:10",
    "members": {"큰아들": "2026-10-04T19:30"},
    "photos": {
        "a": {
            "file": "a.jpg",
            "by": "큰아들",
            "at": "2026-10-04T19:40",
            "caption": "가게",
            "people": None,
            "year": 2018,
            "source": "FAMILY",
            "taken": "2026-09-20",
        },
    },
    "days": {
        "2026-10-10": {
            "memory": [
                {
                    "at": "10:00",
                    "photo": "a",
                    "qa": [["어디예요?", "우리 국밥집이여."]],
                    "care": None,
                    "low": [],
                    "card": [["큰아들", "HEART"]],
                    "ask": None,
                    "close": None,
                }
            ],
            "diary": {
                "at": "19:00",
                "body": "국밥집 이야기를 했어요. 좋았어요.",
                "mood": "GOOD",
                "react": [["큰아들", "REPLY", "엄마 최고"]],
                "draw": None,
            },
        },
        "2026-10-11": {
            "chat": [
                {
                    "at": "08:40",
                    "qa": [["잘 주무셨어요?", "어지럽고 숨이 차."]],
                    "close": None,
                    "low": [],
                    "urgent": {"kind": "BODY", "by": "큰아들", "min": 3},
                }
            ],
        },
    },
}


def _run(monkeypatch, tmp_path, room_id, *extra):
    argv = ["demo_story", "--room-id", str(room_id), "--story", str(tmp_path / "s.json"), "--photos", str(tmp_path)]
    monkeypatch.setattr(sys, "argv", [*argv, "--no-ai", *extra])
    demo_story.main()


def test_fill_and_reset(client, monkeypatch, tmp_path):
    signup(client)
    room_id = make_room(client)["room_id"]
    with SessionLocal() as db:
        db.execute(update(RoomMember).where(RoomMember.room_id == room_id).values(nickname="큰아들"))
        db.commit()
    (tmp_path / "s.json").write_text(json.dumps(STORY, ensure_ascii=False), "utf-8")
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), "orange").save(buf, "JPEG")
    (tmp_path / "a.jpg").write_bytes(buf.getvalue())

    _run(monkeypatch, tmp_path, room_id)
    _run(monkeypatch, tmp_path, room_id, "--reset")

    with SessionLocal() as db:
        count = lambda m: db.scalar(select(func.count()).select_from(m).where(m.room_id == room_id))  # noqa: E731
        assert (count(Photo), count(TalkSession), count(Diary), count(UrgentAlert)) == (1, 3, 1, 1)
        pick = db.scalar(select(DailyPick).where(DailyPick.room_id == room_id, DailyPick.status == "COMPLETED"))
        assert pick.completed_session_id is not None
        assert db.scalar(select(WeeklySummary.published_at).where(WeeklySummary.room_id == room_id)) is not None
        assert db.get(FamilyRoom, room_id).created_at.date().isoformat() == "2026-10-04"
        photo = db.scalar(select(Photo).where(Photo.room_id == room_id))
        assert (photo.taken_at.isoformat(), photo.taken_year) == ("2026-09-20", None)
