"""12/2 주간 이야기 판단과 다음 할 일 (D133) — 표 12줄 상태, 심심이가 할 일, 추천 순서·개수, 지난주 결과."""

import uuid
from datetime import date, timedelta

from app.db import SessionLocal
from app.models import CareDay, FamilyRoom, MoodCheck, Photo, StoryFact, TalkSession, UrgentAlert
from app.services import weekly, weekly_agent
from app.services.weekly_agent import kin_words
from tests.test_weekly import NOW, _at, _diary, _talk
from tests.test_weekly_report import _room

KIN_TALK = ["손주가 왔어", "손주 보고 싶어", "손주랑 놀았지", "손주는 잘 있나"]  # 손주 4번 (3번 넘게)


def _old_room(client) -> int:
    """가족방이 3주 전에 생긴 것으로 — 앞 2주를 '평소'로 견줄 수 있게."""
    room_id = _room(client)
    with SessionLocal() as db:
        db.get(FamilyRoom, room_id).created_at = _at(9) - timedelta(weeks=3)
        db.commit()
    return room_id


def _care(db, room_id, day: date, topic="SLEEP", reaction="SAME"):
    db.add(
        CareDay(
            room_id=room_id,
            care_date=day,
            level="WATCH",
            source="TALK",
            topic=topic,
            heard_on=day,
            asked_at=_at(day.day),
            reaction=reaction,
        )
    )


def _report(client, room_id, week=None):
    with SessionLocal() as db:
        weekly.build(db, room_id, NOW)
    r = client.get(f"/api/rooms/{room_id}/weekly", params={"week_start": week} if week else None)
    assert r.status_code == 200, r.text
    return r.json()["report"]


def test_kin_words_cut_particles_only():
    assert kin_words("손주가 왔어 딸기 먹고 딸네 갔지 형편이 아들이랑") == ["손주", "딸", "아들"]
    assert kin_words("며느리한테, 사위도!") == ["며느리", "사위"]


def test_quiet_week_has_usual_plan_and_one_default_rec(client):
    room_id = _room(client)
    r = _report(client, room_id)
    assert [row["key"] for row in r["rows"]] == [
        "alerts", "missed", "check", "low", "good", "worry", "days", "words", "stops", "heard", "news", "kin"
    ]  # fmt: skip
    assert {row["state"] for row in r["rows"]} == {"same"}
    assert [p["kind"] for p in r["plan"]] == ["USUAL"]
    # 걸리는 줄이 없어도 추천 카드가 비지 않는다 — 소식 남기기 하나 (D134 첫 주 보완)
    assert [(x["kind"], x["title"]) for x in r["recs"]] == [("NEWS", "소식 하나 남기기")]
    assert r["results"] == [] and r["say"] is None


def test_worry_missed_alert_and_kin_make_plan_recs_and_links(client):
    room_id = _old_room(client)
    with SessionLocal() as db:
        _care(db, room_id, date(2026, 11, 10))
        _care(db, room_id, date(2026, 11, 12))
        _talk(db, room_id, _at(11), texts=KIN_TALK)
        db.add(UrgentAlert(room_id=room_id, kind="MOOD", created_at=_at(13), reminded_at=_at(13, 11)))
        db.commit()
    r = _report(client, room_id)
    state = {row["key"]: row["state"] for row in r["rows"]}
    assert (state["worry"], state["kin"], state["alerts"], state["missed"]) == ("watch", "watch", "care", "care")
    kin = next(row for row in r["rows"] if row["key"] == "kin")
    assert kin["say"] == "손주 이야기를 4번 하셨는데 손주 사진이 없어요."
    assert r["plan"][0] == {
        "kind": "CARE",
        "topic": "SLEEP",
        "text": "잠 안부 다시 여쭙기",
        "when": "다음 대화",
        "why": "잠 안부에 '여전하다'고 하셨어요",
        "say": "다음 대화에서 잠 안부를 다시 여쭤볼게요.",
        "id": "p0",
    }
    assert r["say"] == "다음 대화에서 잠 안부를 다시 여쭤볼게요."
    assert [(x["kind"], x["title"]) for x in r["recs"]] == [
        ("CALL", "잠은 잘 주무시는지 여쭤보기"),
        ("PHOTO", "손주 사진 올리기"),
    ]
    assert r["recs"][0]["why"].endswith("심심이도 다음 대화에서 여쭤봐요.")
    links = {row["key"]: row["links"] for row in r["rows"]}
    assert (links["worry"], links["kin"]) == (["p0", "r0"], ["r1"])


def test_said_plan_becomes_rec_with_day_and_recs_stop_at_three(client, monkeypatch):
    monkeypatch.setattr(weekly_agent, "today_kst", lambda: date(2026, 11, 15))  # 말씀하신 지 5일 — 아직 추천
    room_id = _old_room(client)
    with SessionLocal() as db:
        _care(db, room_id, date(2026, 11, 10))
        _care(db, room_id, date(2026, 11, 12))
        _talk(db, room_id, _at(11), texts=KIN_TALK)
        sid = uuid.uuid4()
        db.add(TalkSession(session_id=sid, room_id=room_id, kind="MEMORY", input_mode="VOICE", started_at=_at(12)))
        db.flush()
        db.add(
            StoryFact(
                room_id=room_id,
                session_id=sid,
                source_turn_no=1,
                fact_text="목요일에 무릎 병원에 가신대요.",
                kind="PLAN",
                fact_date=date(2026, 11, 10),
                expires_at=_at(30),
            )
        )
        for weeks_ago in (1, 2):  # 지난 2주 가족 소식 4개씩, 이번 주 0개 → 가족 소식 지켜봄
            for n in range(4):
                _diary(db, room_id, _at(10 + n) - timedelta(weeks=weeks_ago), author_type="FAMILY")
        db.commit()
    r = _report(client, room_id)
    assert [x["kind"] for x in r["recs"]] == ["CALL", "PLAN", "PHOTO"]  # 소식 남기기는 넷째라 빠진다
    plan = r["recs"][1]
    assert (plan["title"], plan["why"], plan["note"]) == (
        "할머니 일정 챙겨드리기",
        "목요일에 무릎 병원에 가신대요.",
        "11월 10일(화)에 말씀하셨어요",
    )
    # 말씀하신 지 7일이 넘으면 지난 일일 수 있어 추천하지 않는다 (12/3)
    monkeypatch.setattr(weekly_agent, "today_kst", lambda: date(2026, 11, 18))
    assert "PLAN" not in [x["kind"] for x in _report(client, room_id)["recs"]]


def test_no_talk_week_calls_and_down_check_is_watch(client):
    """12/3 — 일주일 내내 이야기가 없던 주는 '대화한 날' 지켜봄 + 안부 전화, 마음 체크 '조금 지치셨어요'도 지켜봄."""
    room_id = _old_room(client)
    with SessionLocal() as db:
        db.add(
            MoodCheck(
                room_id=room_id, check_date=date(2026, 11, 12), kind="PHQ9", answers=[1] * 9, total=9, level="DOWN"
            )
        )
        db.commit()
    r = _report(client, room_id)
    rows = {x["key"]: x for x in r["rows"]}
    assert (rows["days"]["state"], rows["check"]["state"]) == ("watch", "watch")
    assert rows["check"]["say"] == "마음 체크에서 '요즘 조금 지치셨어요'가 나왔어요."
    assert (r["recs"][0]["kind"], r["recs"][0]["why"]) == ("CALL", "일주일 동안 심심이와 이야기를 못 나누셨어요.")
    assert r["level"] == "watch"


def test_last_week_results_only_what_can_be_checked(client):
    room_id = _old_room(client)
    with SessionLocal() as db:
        # 지난주: 잠 안부 '여전해' 2번 + 손주 이야기 4번(사진 없음)
        _care(db, room_id, date(2026, 11, 3))
        _care(db, room_id, date(2026, 11, 5))
        _talk(db, room_id, _at(4), texts=KIN_TALK)
        # 이번 주: 잠 안부에 '괜찮다' + 손주 사진이 올라옴
        _care(db, room_id, date(2026, 11, 11), reaction="OK")
        db.add(
            Photo(
                room_id=room_id,
                upload_batch_id=uuid.uuid4(),
                object_key=f"rooms/{room_id}/x/0.jpg",
                source="FAMILY",
                caption="손주 돌잔치",
                uploaded_at=_at(12),
            )
        )
        db.commit()
    r = _report(client, room_id)
    got = [(x["text"], x["after"], x["state"]) for x in r["results"]]
    assert got == [
        ("잠 안부 다시 여쭙기", "괜찮다고 하셨어요", "closed"),
        ("손주 사진 올리기", "올라왔어요", "good"),
    ]
    assert next(row for row in r["rows"] if row["key"] == "kin")["state"] == "good"  # 지난주 지켜봄 → 이번 주 평소
