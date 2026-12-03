"""12/3 어르신 '내 마음' — 심심이가 본 이번 주 (D139). 첫 주·calm·watch·care 문장, 비밀 대화, 준비한 도움 하나."""

from datetime import date

from app.db import SessionLocal
from app.models import UrgentAlert
from app.services import elder_note, weekly
from tests.conftest import add_photos, connect_device
from tests.test_weekly import NOW, _at, _diary, _talk
from tests.test_weekly_agent_1202 import _care, _old_room


def _device(client, room_id):
    add_photos(room_id)  # 기기 연결은 사진 3장부터
    connect_device(client, room_id)


def _note(client, room_id, build=True):
    if build:
        with SessionLocal() as db:
            weekly.build(db, room_id, NOW)  # 11/9 주 주간 기록
    _device(client, room_id)
    r = client.get("/api/elder/weekly-note")
    assert r.status_code == 200, r.text
    return r.json()


def test_first_week_has_state_only(client):
    room_id = _old_room(client)
    n = _note(client, room_id, build=False)
    assert (n["face"], n["state"], n["plan"], n["rows"], n["recs"]) == ("hello", elder_note.FIRST, None, [], [])


def test_calm_week_counts_talk_days(client):
    room_id = _old_room(client)
    with SessionLocal() as db:
        for day in (10, 11, 12):
            _talk(db, room_id, _at(day), texts=("좋았지",))
        db.commit()
    n = _note(client, room_id)
    assert (n["week_start"], n["week_end"]) == ("2026-11-09", "2026-11-15")
    assert (n["face"], n["state"]) == ("smile", elder_note.CALM)
    assert n["rows"] == [{"kind": "chat", "text": "사흘 동안 저와 이야기하셨어요."}]
    assert len(n["recs"]) == 1


def test_watch_week_says_topic_dates_reaction_and_same_promise_as_family(client):
    room_id = _old_room(client)
    with SessionLocal() as db:
        _care(db, room_id, date(2026, 11, 10))
        _care(db, room_id, date(2026, 11, 12))  # 잠 이야기 2번, '여전하다'
        db.commit()
    n = _note(client, room_id)
    assert (n["face"], n["state"]) == ("ask", "제가 보니 요즘 잠을 조금 설치시는 것 같아요.")
    # 가족 '심심이가 할 일'(잠 안부 다시 여쭙기)과 같은 항목
    assert n["plan"] == "다음에 또 잠은 어떠셨는지 여쭤볼게요."
    assert n["rows"] == [
        {"kind": "talk", "text": "10일과 12일에 잠 이야기를 하셨어요."},
        {"kind": "redo", "text": "그래서 여쭤봤더니 아직 그대로라고 하셨어요."},
    ]
    # 잠 이야기를 하신 주는 수다가 먼저
    assert (n["recs"][0]["kind"], n["recs"][0]["why"]) == ("CHAT", "요즘 잠 이야기를 하셨어요")


def test_care_week_does_not_say_worry_and_keeps_private_talk_out(client):
    room_id = _old_room(client)
    with SessionLocal() as db:
        db.add(UrgentAlert(room_id=room_id, kind="MOOD", created_at=_at(13)))
        _talk(db, room_id, _at(11), texts=("애들한테는 비밀인데 요즘 너무 힘들어",), private=True)
        db.commit()
    _device(client, room_id)
    with SessionLocal() as db:
        weekly.build(db, room_id, NOW)
    r = client.get("/api/elder/weekly-note")
    n = r.json()
    assert (n["face"], n["state"], n["plan"]) == ("ask", "요즘 마음이 무거우시다고 하셨지요.", elder_note.CALL_ME)
    assert n["rows"] == [{"kind": "chat", "text": "하루 동안 저와 이야기하셨어요."}]  # 이야기한 날만 (D55 ③)
    for word in ("비밀", "힘들어", "살펴", "지켜"):
        assert word not in r.text


def test_news_only_when_unread_and_last_week_rec_is_not_repeated(client):
    room_id = _old_room(client)
    day = date(2026, 11, 20)
    with SessionLocal() as db:
        kinds = [r["kind"] for r in elder_note.recs(db, room_id, day, "TOPIC:LONELY")]
        assert "NEWS" not in kinds  # 안 들은 소식이 없으면 후보에서 빠진다
        _diary(db, room_id, _at(14), author_type="FAMILY")
        db.commit()
        got = elder_note.recs(db, room_id, day, "TOPIC:LONELY")
        assert [(r["kind"], r["why"]) for r in got] == [("NEWS", "가족 소식이 1개 와 있어요")]
        # 상태에 맞는 것은 지난주에 권했어도 다시 권한다
        assert elder_note.recs(db, room_id, day, "TOPIC:LONELY", before={"NEWS"})[0]["kind"] == "NEWS"
        # 그 밖엔 같은 기록이어도 지난주에 권한 것은 내지 않는다
        plain = elder_note.recs(db, room_id, day, None)[0]["kind"]
        assert elder_note.recs(db, room_id, day, None, before={plain})[0]["kind"] != plain
