"""주간 이야기 A안 (D123): 맨 위 신호(코드)·결론 한 줄·칸 5개, AI 맨 위 보고 검사, 심심이가 여쭤보기."""

import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import func, select

from app.ai import weekly as weekly_ai
from app.ai.schemas import WeeklyCard, WeeklyCards
from app.config import TZ
from app.db import SessionLocal
from app.models import FamilyAsk, FamilyRoom, MoodCheck, Notification, TalkSession, UrgentAlert, WeeklySummary
from app.services import weekly, weekly_report
from tests.conftest import make_room, setup_elder, signup
from tests.test_mood_signal import _say, _start
from tests.test_weekly import NOW, _at, _diary, _talk

WEEK = date(2026, 11, 9)


def _room(client) -> int:
    signup(client)
    return make_room(client)["room_id"]


def _signal(room_id, week=WEEK):
    with SessionLocal() as db:
        sig = weekly_report.signal(db, room_id, week)
        return sig["level"], sig["line"], sig["tags"]


def test_quiet_week_is_calm(client):
    room_id = _room(client)  # 그 주 뒤에 생긴 방 — 아무 기록이 없어도 신호 없이 '시작 전' (12/3)
    assert _signal(room_id) == ("calm", "아직 이야기를 나누기 전이에요.", {})
    with SessionLocal() as db:
        _talk(db, room_id, _at(10), texts=("응 잘 지냈어",))
        db.commit()
    assert _signal(room_id) == ("calm", "평소처럼 잘 지내셨어요.", {})


def test_no_talk_all_week_is_watch(client):
    """그 주 전에 생긴 방인데 일주일 내내 대화·일기가 없으면 '잘 지내셨어요'가 아니라 지켜봐요 (12/3 실서버)."""
    room_id = _room(client)
    with SessionLocal() as db:
        db.get(FamilyRoom, room_id).created_at = _at(9) - timedelta(weeks=1)
        db.commit()
    assert _signal(room_id)[:2] == ("watch", "일주일 동안 심심이와 이야기를 못 나누셨어요.")


def test_mood_days_two_is_watch_three_is_care(client):
    room_id = _room(client)
    with SessionLocal() as db:
        _diary(db, room_id, _at(10), "UPSET")
        _diary(db, room_id, _at(11), "LONELY")
        db.commit()
    level, _, tags = _signal(room_id)
    assert (level, tags["diary"]["tone"]) == ("watch", "watch")
    with SessionLocal() as db:
        _diary(db, room_id, _at(12), "UPSET")
        db.commit()
    assert _signal(room_id)[:2] == ("care", "속상하거나 쓸쓸한 날이 많았어요.")


def test_urgent_and_hard_check_are_care_and_come_first(client):
    room_id = _room(client)
    with SessionLocal() as db:
        _diary(db, room_id, _at(10), "UPSET")
        _diary(db, room_id, _at(11), "LONELY")
        db.add(
            MoodCheck(
                room_id=room_id, check_date=date(2026, 11, 12), kind="PHQ9", answers=[3] * 9, total=27, level="HARD"
            )
        )
        db.add(UrgentAlert(room_id=room_id, kind="MOOD", created_at=_at(13)))
        db.commit()
    level, line, tags = _signal(room_id)
    assert (level, line) == ("care", "힘든 말씀을 하신 날이 있었어요.")
    assert tags["mind"]["tone"] == "care"


def test_shorter_talk_than_last_two_weeks_is_watch(client):
    room_id = _room(client)
    with SessionLocal() as db:
        db.execute(  # 가족방이 3주 전에 생긴 것으로 — 앞 2주를 견줄 수 있게
            weekly_report.FamilyRoom.__table__.update()
            .where(weekly_report.FamilyRoom.room_id == room_id)
            .values(created_at=_at(10) - timedelta(weeks=3))
        )
        long_said = ["어릴 때 고향 바다에서 조개를 많이 캤었지 그때가 참 좋았어"]
        for weeks_ago in (1, 2):
            _talk(db, room_id, _at(10) - timedelta(weeks=weeks_ago), texts=long_said)
            _talk(db, room_id, _at(11) - timedelta(weeks=weeks_ago), texts=long_said)
        _talk(db, room_id, _at(10), texts=["응"])
        _talk(db, room_id, _at(11), texts=["응"])
        db.commit()
    level, line, tags = _signal(room_id)
    assert (level, line, tags["talk"]["text"]) == ("watch", "대답이 평소보다 짧아지셨어요.", "대답이 짧아졌어요")


def test_report_shape_in_weekly_response(client):
    room_id = _room(client)
    with SessionLocal() as db:
        _talk(db, room_id, _at(10), texts=["고향 바다 이야기"])
        _talk(db, room_id, _at(11), kind="ALBUM", texts=["옛날 사진이네"])
        _diary(db, room_id, _at(12), "GOOD")
        _diary(db, room_id, _at(13), "GOOD", author_type="FAMILY")
        db.commit()
        weekly.build(db, room_id, NOW)
    report = client.get(f"/api/rooms/{room_id}/weekly").json()["report"]
    assert report["level"] == "calm"
    assert report["talk"]["sessions"] == 1  # 사진첩 대화는 대화 칸에서 세지 않는다
    assert report["talk"]["per_day"][1] == 1
    assert report["diary"]["moods"][3] == "GOOD"
    assert [n["heard"] for n in report["news"]["items"]] == [False]
    assert len(report["album"]["items"]) == 1
    assert report["talk"]["cmp"] is None  # 앞 2주는 가족방이 생기기 전
    assert report["pending_ask"] is None


def test_second_week_shows_numbers_but_no_judgement(client):
    """가족방 2주째: 앞 1주와 비교 막대는 나오고, '짧아졌어요' 표시·신호는 앞 2주가 찰 때까지 없다."""
    room_id = _room(client)
    with SessionLocal() as db:
        db.execute(  # 가족방이 한 주 전에 생긴 것으로 — 앞 주가 1주뿐
            weekly_report.FamilyRoom.__table__.update()
            .where(weekly_report.FamilyRoom.room_id == room_id)
            .values(created_at=_at(3))
        )
        _talk(db, room_id, _at(3), texts=["고향 바닷가에서 조개를 많이 캤었지"])
        _talk(db, room_id, _at(10), texts=["응"])
        db.commit()
        weekly.build(db, room_id, NOW)
    report = client.get(f"/api/rooms/{room_id}/weekly").json()["report"]
    assert report["talk"]["cmp"] == {"days": [1.0, 1], "words": [5.0, 1.0]}
    assert report["diary"]["cmp"] == [0.0, 0]
    assert len(report["talk"]["trend"]) == 2
    assert report["talk"]["tag"] is None
    assert report["level"] == "calm"


def test_report_of_drops_rule_breakers():
    pairs = [{"ref": "a1", "question": "q", "said": "설악산 단풍 구경 갔지"}]
    out = WeeklyCards(
        cards=[WeeklyCard(ref="a1", answer="단풍 구경 가셨대요.", quote="단풍 구경")],
        headline="치매가 걱정돼요",  # 금지어
        story="설악산 단풍을 보러 가셨대요.",
        keywords=["설악산", "단풍", "바다"],  # 바다는 하신 말에 없다
        asks=["단풍은 예뻤어요?", "요즘 어떠세요"],  # 물음표 없는 것은 버린다
    )
    assert weekly_ai.report_of(out, pairs, "calm") == {
        "level": "calm",
        "headline": "",
        "story": "설악산 단풍을 보러 가셨대요.",
        "keywords": ["설악산", "단풍"],
        "asks": ["단풍은 예뻤어요?"],
    }


def test_ai_headline_only_when_signal_still_same(client):
    room_id = _room(client)
    with SessionLocal() as db:
        weekly.build(db, room_id, NOW)
        row = db.scalar(select(WeeklySummary).where(WeeklySummary.room_id == room_id))
        row.report = {"level": "calm", "headline": "잘 지내셨대요.", "asks": ["요즘 어떠세요?"]}
        db.commit()
        assert weekly_report.build(db, row, latest=True)["headline"] == "잘 지내셨대요."
        _diary(db, room_id, _at(10), "UPSET")
        _diary(db, room_id, _at(11), "UPSET")
        db.commit()
        assert weekly_report.build(db, row, latest=True)["headline"] == "속상하거나 쓸쓸한 날이 많았어요."


def _ready_week(room_id, asks=("요즘 잠은 잘 주무세요?", "감은 잘 말랐어요?")) -> str:
    """오늘이 든 주의 줄 — 여쭤보기는 그 주 report.asks 에서만 고른다."""
    with SessionLocal() as db:
        weekly.build(db, room_id, datetime.now(TZ))
        row = db.scalar(select(WeeklySummary).where(WeeklySummary.room_id == room_id))
        row.report = {"level": "calm", "asks": list(asks)}
        db.commit()
        return row.week_start.isoformat()


def test_ask_only_suggested_question_and_one_waiting(client):
    room_id = _room(client)
    week = _ready_week(room_id)
    path = f"/api/rooms/{room_id}/weekly/asks"
    bad = client.post(path, json={"week_start": week, "question": "아무 말이나 여쭤봐"})
    assert (bad.status_code, bad.json()["code"]) == (404, "ASK_NOT_FOUND")
    ok = client.post(path, json={"week_start": week, "question": "감은 잘 말랐어요?"})
    assert ok.status_code == 201, ok.text
    again = client.post(path, json={"week_start": week, "question": "요즘 잠은 잘 주무세요?"})
    assert (again.status_code, again.json()["code"]) == (409, "ASK_WAITING")
    report = client.get(f"/api/rooms/{room_id}/weekly").json()["report"]
    assert report["pending_ask"]["question"] == "감은 잘 말랐어요?"
    assert report["log"][-1]["next"] is True


def test_asked_in_next_talk_and_answer_goes_to_family(client):
    ctx = setup_elder(client)
    room_id = ctx["room_id"]
    week = _ready_week(room_id)
    made = client.post(f"/api/rooms/{room_id}/weekly/asks", json={"week_start": week, "question": "감은 잘 말랐어요?"})
    assert made.status_code == 201, made.text
    sid = _start(client, ctx)
    with SessionLocal() as db:
        first = db.get(TalkSession, uuid.UUID(sid)).turns[0]
        assert first["text"].endswith("궁금해하세요. 감은 잘 말랐어요?") and first["ask_id"]
    _say(client, sid, "응 잘 말랐어")
    with SessionLocal() as db:
        ask = db.scalar(select(FamilyAsk).where(FamilyAsk.room_id == room_id))
        assert (ask.answer, ask.answered_at is not None) == ("응 잘 말랐어", True)
        sent = db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.room_id == room_id, Notification.kind == "ASK_ANSWERED")
        )
        assert sent == 1
    sid2 = _start(client, ctx, kind="CHAT")  # 다음 대화에는 다시 여쭙지 않는다
    with SessionLocal() as db:
        assert "ask_id" not in db.get(TalkSession, uuid.UUID(sid2)).turns[0]


def test_answer_card_until_each_family_checks_and_row_stays(client):
    """12/10 — 주간 이야기 기간이 끝난 뒤 온 답도 맨 위 카드·'심심이가 할 일' 줄에 보이고, 카드는 가족마다 닫힌다."""
    from tests.conftest import add_photos, connect_device
    from tests.test_reactions import _join

    owner = signup(client)
    room_id = make_room(client)["room_id"]
    add_photos(room_id)
    connect_device(client, room_id)
    ctx = {"room_id": room_id, "pick": client.get("/api/elder/home").json()["today_pick"]}
    _join(client, room_id)  # 이제 손주로 로그인
    week = _ready_week(room_id)
    made = client.post(f"/api/rooms/{room_id}/weekly/asks", json={"week_start": week, "question": "감은 잘 말랐어요?"})
    assert made.status_code == 201, made.text
    with SessionLocal() as db:  # 가장 최근 주간 이야기가 지난주 — 답은 그 기간이 끝난 뒤에 온다
        row = db.scalar(select(WeeklySummary).where(WeeklySummary.room_id == room_id))
        row.week_start -= timedelta(weeks=1)
        db.commit()
    sid = _start(client, ctx)
    _say(client, sid, "응 잘 말랐어")

    def weekly_now():
        body = client.get(f"/api/rooms/{room_id}/weekly").json()
        rows = [r for r in body["report"]["results"] if r["text"] == "‘감은 잘 말랐어요?’ 여쭤보기"]
        return body["new_answers"], rows

    cards, rows = weekly_now()
    assert [(c["question"], c["answer"], c["mine"], c["urgent"]) for c in cards] == [
        ("감은 잘 말랐어요?", "응 잘 말랐어", True, False)
    ]
    assert rows and rows[0]["after"] == "“응 잘 말랐어”"
    assert client.post(f"/api/notifications/{cards[0]['notification_id']}/read").status_code in (200, 204)
    cards, rows = weekly_now()
    assert cards == [] and rows  # 닫아도 아래 줄은 남는다

    assert client.post("/api/auth/login", json={"email": owner["email"], "password": "test1234"}).status_code == 200
    cards, _ = weekly_now()
    assert [(c["who"], c["mine"]) for c in cards] == [("손주", False)]  # 방장은 아직 안 닫았다
    with SessionLocal() as db:  # 위급이라 답 글을 안 적은 경우 — 화면이 '급한 알림을 확인해 주세요'
        db.scalar(select(FamilyAsk).where(FamilyAsk.room_id == room_id)).answer = None
        db.get(TalkSession, uuid.UUID(sid)).emotion_flag = "RISK"
        db.commit()
    cards, _ = weekly_now()
    assert (cards[0]["answer"], cards[0]["urgent"]) == (None, True)


# ---------------------------------------------------------------- 12/3 편지형 맨 위 (D138)
def _letter(room_id, level="care", headline="결론", latest=True):
    with SessionLocal() as db:
        sig = weekly_report.signal(db, room_id, WEEK)
        sig["level"] = level
        return weekly_report._letter(db, room_id, WEEK, sig, headline, latest, {})


def test_letter_photo_is_most_talked_photo(client):
    from tests.conftest import add_photos

    room_id = setup_elder(client)["room_id"]
    a, b, _ = add_photos(room_id)
    talks = (
        (a, "응", False),
        (b, "바닷가에서 조개를 한 바구니씩 캤지", False),
        (a, "비밀 이야기 아주 길게 했어요 정말로", True),
    )
    with SessionLocal() as db:
        for pid, text, private in talks:
            db.add(
                TalkSession(
                    session_id=uuid.uuid4(),
                    room_id=room_id,
                    kind="ALBUM",
                    input_mode="VOICE",
                    started_at=_at(10),
                    photo_id=pid,
                    private_flag=private,
                    turns=[{"turn_no": 1, "speaker": "ELDER", "text": text}],
                )
            )
        db.commit()
    letter = _letter(room_id, level="calm")
    assert letter["photo"]["photo_id"] == b  # 비밀 대화는 세지 않는다
    assert letter["signal"] is None  # 평소면 신호 줄 없음


def test_letter_alert_line_says_when_and_who(client):
    room_id = _room(client)
    with SessionLocal() as db:
        db.add(UrgentAlert(room_id=room_id, kind="MOOD", created_at=_at(10, 19)))  # 화요일 저녁
        db.commit()
    assert _letter(room_id)["signal"] == {
        "line": "화요일 저녁 힘든 말씀을 하셨어요",
        "sub": "연락한 가족이 아직 없어요",
    }
    assert _letter(room_id, latest=False)["signal"]["sub"] == "연락한 가족이 없었어요"
    with SessionLocal() as db:
        alert = db.scalar(select(UrgentAlert).where(UrgentAlert.room_id == room_id))
        alert.acked_at = _at(10, 19, 20)
        db.commit()
    assert _letter(room_id)["signal"]["sub"] == "가족님이 20분 뒤 연락했어요"


def test_letter_quiet_week_says_last_talk(client):
    room_id = _room(client)
    with SessionLocal() as db:
        db.get(FamilyRoom, room_id).created_at = _at(1)
        _talk(db, room_id, _at(6), texts=("응",))
        db.commit()
    assert _letter(room_id, level="watch", headline="일주일")["signal"] == {
        "line": "일주일",
        "sub": "마지막 이야기 11월 6일(금)",
    }
