"""시연 자료의 날짜·기분·멱등성과 기존 자료 보존을 확인한다."""

import sys
import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.config import TZ
from app.db import SessionLocal
from app.models import Diary, FamilyRoom, MoodCheck, Notification, TalkSession, WeeklySummary
from app.services import weekly
from scripts import demo_data
from scripts.demo_data import fill
from tests.conftest import make_room, signup

NOW = datetime(2026, 11, 16, 9, tzinfo=TZ)


def test_monthly_refreshes_empty_summary_and_preserves_records(client, monkeypatch):
    signup(client)
    room_id = make_room(client)["room_id"]
    now = datetime(2026, 12, 3, 9, tzinfo=TZ)
    weeks = demo_data.completed_weeks(now)
    ends = [end.date().isoformat() for end in weeks]
    assert ends == ["2026-11-08", "2026-11-15", "2026-11-22", "2026-11-29"]
    latest = weekly.window(now)[2]
    real_at = weeks[0] - timedelta(days=4)
    real_talk_id = uuid.uuid4()
    with SessionLocal() as db:
        assert weekly.build(db, room_id, now) is False
        empty = db.scalar(select(WeeklySummary).where(WeeklySummary.room_id == room_id))
        assert empty.memory_days == empty.diary_days == 0
        summary_id = empty.summary_id
        real_diary = Diary(
            room_id=room_id,
            author_type="ELDER",
            body="기존 일기",
            mood="GOOD",
            illustration_type="NONE",
            request_id=uuid.uuid4(),
            posted_at=real_at,
        )
        real_turns = [{"turn_no": 1, "speaker": "ELDER", "text": "기존 대화", "created_at": real_at.isoformat()}]
        db.add(real_diary)
        db.add(
            TalkSession(
                session_id=real_talk_id,
                room_id=room_id,
                kind="MEMORY",
                input_mode="VOICE",
                started_at=real_at,
                turn_count=1,
                turns=real_turns,
            )
        )
        db.commit()
        real_diary_id = real_diary.diary_id

    monkeypatch.setattr(
        sys, "argv", ["demo_data", "--room-id", str(room_id), "--monthly-apply", "--as-of", now.isoformat()]
    )
    demo_data.main()
    with SessionLocal.begin() as db:
        assert demo_data.fill_monthly(db, room_id, weeks) == {"sessions": 0, "diaries": 0, "weekly_summaries": 0}
        assert db.get(WeeklySummary, summary_id).memory_days == db.get(WeeklySummary, summary_id).diary_days == 2
        sessions = db.scalars(select(TalkSession).where(TalkSession.room_id == room_id)).all()
        diaries = db.scalars(select(Diary).where(Diary.room_id == room_id)).all()
        assert len(sessions) == len(diaries) == 9
        assert db.get(TalkSession, real_talk_id).turns == real_turns
        assert db.get(Diary, real_diary_id).body == "기존 일기"
        # 시연 화면에 보이는 글이라 '[시연용]' 같은 표시를 붙이지 않는다 (12/3 홍진성)
        assert not any("[시연용]" in turn["text"] for session in sessions for turn in session.turns)
        assert not any("[시연용]" in diary.body for diary in diaries)
        # 네 주 모두 AI 요약을 한 번 불렀다 (mock)
        rows = db.scalars(select(WeeklySummary).where(WeeklySummary.room_id == room_id)).all()
        assert len(rows) == 4 and all(row.model_version != "none" for row in rows)

    for index, end in enumerate(weeks):
        week = weekly.window(end)[2]
        result = client.get(f"/api/rooms/{room_id}/weekly", params={"week_start": week.isoformat()})
        assert result.status_code == 200, result.text
        summary = result.json()
        assert summary["memory_days"] == summary["diary_days"] == len(summary["diaries"]) == (3 if index == 0 else 2)
        assert summary["talk_volume"]["turns"] == (3 if index == 0 else 2)
        if week == latest:
            assert summary["next_week_start"] is None


def test_monthly_preview_does_not_open_database(monkeypatch, capsys):
    monkeypatch.setattr(demo_data.settings, "APP_ENV", "deploy")
    monkeypatch.setattr(demo_data, "SessionLocal", lambda: pytest.fail("미리보기는 DB를 열면 안 됩니다"))
    monkeypatch.setattr(sys, "argv", ["demo_data", "--room-id", "7", "--monthly-preview", "--as-of", "2026-12-03"])
    demo_data.main()
    output = capsys.readouterr().out
    assert "방 7" in output
    assert "2026-11-02 ~ 2026-11-08" in output
    assert "2026-11-23 ~ 2026-11-29" in output


def test_fill_preserves_existing_and_is_repeatable(client):
    signup(client)
    room_id = make_room(client)["room_id"]
    with SessionLocal() as db:
        first = fill(db, room_id, NOW)
        assert first == {
            "sessions": 5,
            "diaries": 6,
            "mood_checks": 1,
            "weekly_summaries": 1,
            "hearts": 1,
            "notifications": 3,
            "story_facts": 1,
        }
        talks = db.scalars(select(TalkSession).where(TalkSession.room_id == room_id)).all()
        assert len({s.started_at.astimezone(TZ).date() for s in talks}) == 5
        assert sum(s.emotion_flag == "LOW" for s in talks) == 1
        assert all({"turn_no", "speaker", "text", "created_at"} <= set(t) for s in talks for t in s.turns)
        assert all(t["reply_to_turn_no"] == 1 for s in talks for t in s.turns if t["speaker"] == "ELDER")
        diaries = db.scalars(select(Diary).where(Diary.room_id == room_id)).all()
        assert {d.mood for d in diaries} == {"GOOD", "SO_SO", "UPSET", "LONELY"}
        diaries[0].body = "기존에 수정한 글은 보존"
        db.commit()
        assert fill(db, room_id, NOW) == dict.fromkeys(first, 0)
        db.refresh(diaries[0])
        assert diaries[0].body == "기존에 수정한 글은 보존"
        check = db.scalar(select(MoodCheck).where(MoodCheck.room_id == room_id))
        assert check.check_date.isoformat() == "2026-11-06"
        summary = db.scalar(select(WeeklySummary).where(WeeklySummary.room_id == room_id))
        assert summary.week_start.isoformat() == "2026-11-09"
        assert summary.memory_days == 5
        assert summary.diary_days == 4
        assert 1 <= len(summary.qa_list) <= 4
        family = [d for d in diaries if d.author_type == "FAMILY"]
        assert len(family) == 2
        assert all(
            d.author_user_id == db.get(FamilyRoom, room_id).owner_user_id and d.elder_read_at is None for d in family
        )
        hearts = [r for d in diaries for r in d.reactions]
        assert len(hearts) == 1 and hearts[0]["kind"] == "HEART"
        notices = db.scalars(
            select(Notification).where(
                Notification.room_id == room_id, Notification.kind.in_(["DIARY_POSTED", "DEVICE_CONNECTED"])
            )
        ).all()
        assert len(notices) == 3 and all(n.sent_at == NOW for n in notices)


def test_missing_or_closed_room_does_nothing(client):
    signup(client)
    room_id = make_room(client)["room_id"]
    with SessionLocal() as db:
        db.get(FamilyRoom, room_id).status = "CLOSED"
        db.commit()
        for invalid in (room_id, -1):
            with pytest.raises(ValueError, match="가족방이 없거나 닫혀"):
                fill(db, invalid, NOW)
        assert db.scalar(select(TalkSession).where(TalkSession.room_id == room_id)) is None
        assert db.scalar(select(Diary).where(Diary.room_id == room_id)) is None
        assert db.scalar(select(MoodCheck).where(MoodCheck.room_id == room_id)) is None


def test_deploy_requires_force_before_database_access(monkeypatch):
    monkeypatch.setattr(demo_data.settings, "APP_ENV", "deploy")
    monkeypatch.setattr(sys, "argv", ["demo_data", "--room-id", "1"])
    monkeypatch.setattr(demo_data, "SessionLocal", lambda: pytest.fail("배포 보호 전에 DB를 열면 안 됩니다"))
    with pytest.raises(SystemExit) as exc:
        demo_data.main()
    assert exc.value.code == 1


def test_cli_force_outputs_counts_without_personal_text(client, monkeypatch, capsys):
    signup(client)
    room = make_room(client)["room_id"]
    monkeypatch.setattr(demo_data.settings, "APP_ENV", "deploy")
    monkeypatch.setattr(demo_data, "now_kst", lambda: NOW)
    monkeypatch.setattr(sys, "argv", ["demo_data", "--room-id", str(room), "--force"])
    demo_data.main()
    output = capsys.readouterr().out
    assert "notifications: 3" in output
    assert "순자" not in output and "마당" not in output and "산책" not in output
    demo_data.main()
    output = capsys.readouterr().out
    assert "sessions: 0" in output and "diaries: 0" in output and "notifications: 0" in output


def test_demo_story_is_repeatable_and_available_next_day(client, monkeypatch):
    from datetime import timedelta

    from app.ai import story
    from app.models import StoryFact

    signup(client)
    room_id = make_room(client)["room_id"]
    with SessionLocal() as db:
        fill(db, room_id, NOW)
        fill(db, room_id, NOW)
        facts = db.scalars(select(StoryFact).where(StoryFact.room_id == room_id)).all()
        assert len(facts) == 1
        fact = facts[0]
        assert fact.source_turn_no == 2 and fact.used_at is None
        monkeypatch.setattr(story, "today_kst", lambda: (NOW + timedelta(days=1)).date())
        assert story.pick(db, room_id).fact_id == fact.fact_id
