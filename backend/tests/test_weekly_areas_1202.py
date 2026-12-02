"""12/2 주간 이야기 세 칸 (D129) — 가족 소식 AI 한 줄·주제, 사진첩 주제 묶기, 내 마음 결과 단계."""

from sqlalchemy import select

from app.ai import llm, news
from app.ai import weekly as weekly_ai
from app.ai.schemas import NewsLine, WeeklyCards, WeeklyTheme
from app.db import SessionLocal
from app.models import Diary
from app.services import weekly
from tests.test_family_diary import _post
from tests.test_weekly import NOW, _at, _diary
from tests.test_weekly_report import _room


def test_news_line_check():
    assert news.check(NewsLine(line="친구와 다녀온 카페 이야기를 전했어요.", topic="먹거리·카페")) == (
        "친구와 다녀온 카페 이야기를 전했어요.",
        "먹거리·카페",
    )
    assert news.check(NewsLine(line="카페에 다녀왔다", topic="카페")) == (None, None)  # '요' 아님·목록 밖 주제
    assert news.check(NewsLine(line="가" * 31 + "요", topic="취미")) == (None, "취미")  # 너무 긺


def test_first_sentence():
    assert news.first_sentence("오늘 공원을 걸었어요. 날이 좋았어요.") == "오늘 공원을 걸었어요."
    assert news.first_sentence("줄바꿈\n다음 줄") == "줄바꿈"
    assert news.first_sentence("가" * 40) == "가" * 29 + "…"


def test_family_diary_gets_news_line_after_post(client, monkeypatch):
    room_id = _room(client)
    seen = []

    def fake(prompt, data, schema):
        seen.append((prompt, data["body"]))
        return NewsLine(line="공원을 걸은 소식을 전했어요.", topic="나들이·여행")

    monkeypatch.setattr(llm, "call_json", fake)
    diary_id = _post(client, room_id).json()["diary_id"]
    with SessionLocal() as db:
        d = db.get(Diary, diary_id)
        assert (d.news_line, d.news_topic) == ("공원을 걸은 소식을 전했어요.", "나들이·여행")
    assert seen == [("news_line", "오늘 공원을 걸었어요.")]


def test_family_diary_news_line_failure_keeps_empty(client, monkeypatch):
    room_id = _room(client)

    def fail(*a, **kw):
        raise llm.LlmError("down")

    monkeypatch.setattr(llm, "call_json", fail)
    assert _post(client, room_id).status_code == 201  # AI 가 실패해도 일기는 올라간다
    with SessionLocal() as db:
        assert db.scalar(select(Diary.news_line).where(Diary.room_id == room_id)) is None


def test_report_news_newest_first_with_fallback_and_topics(client):
    room_id = _room(client)
    with SessionLocal() as db:
        _diary(db, room_id, _at(10), author_type="FAMILY")  # AI 한 줄 없음 → 쓴 글 첫 문장
        d = db.get(Diary, _diary(db, room_id, _at(12), author_type="FAMILY"))
        d.news_line, d.news_topic = "카페 이야기를 전했어요.", "먹거리·카페"
        db.commit()
        weekly.build(db, room_id, NOW)
    got = client.get(f"/api/rooms/{room_id}/weekly").json()["report"]["news"]
    assert [n["text"] for n in got["items"]] == ["카페 이야기를 전했어요.", "저장하면 안 되는 테스트 본문"]
    assert [n["date"] for n in got["items"]] == ["2026-11-12", "2026-11-10"]
    assert got["topics"] == ["먹거리·카페"]


def test_album_of_one_photo_per_theme_and_real_quotes():
    pairs = [
        {"ref": "a1", "kind": "ALBUM", "photo_id": 7, "said": "아버지랑 같이 갔던 곳이야"},
        {"ref": "a2", "kind": "ALBUM", "photo_id": 7, "said": "큰딸이랑 막내랑 다 같이 갔지"},
        {"ref": "a3", "kind": "ALBUM", "photo_id": 8, "said": "바람이 많이 불었지"},
        {"ref": "a4", "kind": "MEMORY", "photo_id": 9, "said": "회상 대화 답"},
    ]
    out = WeeklyCards(
        cards=[],
        album_line="산과 바닷가 사진 이야기를 나누셨어요.",
        themes=[
            # 다른 사진(a1 은 7, a3 은 8)을 섞은 주제 → 버림 (12/2 실제 AI 가 한 사건처럼 섞음)
            WeeklyTheme(title="가족 바다 여행", refs=["a1", "a3"], text="아버지와 바다에 가셨어요.", quote="바람이"),
            WeeklyTheme(
                title="아버지와 갔던 곳",
                refs=["a1", "a2"],
                text="가족과 갔던 곳을 이야기하셨어요.",
                quote="아버지랑 같이 갔던 곳",
            ),
            WeeklyTheme(title="바닷가", refs=["a3", "a4"], text="바람 이야기를 하셨어요.", quote="파도가 쳤지"),
            WeeklyTheme(title="치매", refs=["a3"], text="걱정하셨어요.", quote="바람이"),  # a3 은 앞에서 씀
        ],
    )
    got = weekly_ai.album_of(out, pairs, {7: "/api/media/7.jpg", 8: "/api/media/8.jpg"})
    assert got["line"] == "산과 바닷가 사진 이야기를 나누셨어요."
    assert got["themes"] == [
        {
            "title": "아버지와 갔던 곳",
            "text": "가족과 갔던 곳을 이야기하셨어요.",
            "quote": "아버지랑 같이 갔던 곳",
            "photo": "/api/media/7.jpg",
        },
        # 회상(a4)은 사진첩 칸이 아니라 빠지고, 원문에 없는 구절은 비운다
        {"title": "바닷가", "text": "바람 이야기를 하셨어요.", "quote": "", "photo": "/api/media/8.jpg"},
    ]


def test_fill_album_only_adds_album_to_old_week(client, monkeypatch):
    """D129 전에 만든 주 — 사진첩 칸만 더하고 결론 한 줄 등은 그대로, 두 번째는 부르지 않는다."""
    import uuid

    from app.models import TalkSession, WeeklySummary

    room_id = _room(client)
    with SessionLocal() as db:
        db.add(
            TalkSession(
                session_id=uuid.uuid4(),
                room_id=room_id,
                kind="ALBUM",
                input_mode="VOICE",
                started_at=_at(11),
                turns=[
                    {"turn_no": 1, "speaker": "AI", "text": "어디서 찍으셨어요?"},
                    {"turn_no": 2, "speaker": "ELDER", "text": "바닷가에서 조개 캤지", "reply_to_turn_no": 1},
                ],
            )
        )
        db.commit()
        weekly.build(db, room_id, NOW)
        row = db.scalar(select(WeeklySummary).where(WeeklySummary.room_id == room_id))
        row.model_version, row.report = "claude-haiku-4.5", {"level": "calm", "headline": "그대로"}
        db.commit()
        week = row.week_start
    calls = []

    def fake(prompt, data, schema):
        calls.append(data["album_refs"])
        return WeeklyCards(
            cards=[],
            themes=[WeeklyTheme(title="바닷가", refs=["a1"], text="조개 캔 이야기를 하셨어요.", quote="조개 캤지")],
        )

    monkeypatch.setattr(llm, "call_json", fake)
    with SessionLocal() as db:
        assert weekly_ai.fill_album(db, room_id, week) is True
        assert weekly_ai.fill_album(db, room_id, week) is False  # 이미 채움
        report = db.scalar(select(WeeklySummary.report).where(WeeklySummary.room_id == room_id))
    assert calls == [["a1"]]
    assert report["headline"] == "그대로"
    assert [t["title"] for t in report["album"]["themes"]] == ["바닷가"]
