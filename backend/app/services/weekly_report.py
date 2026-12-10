"""주간 이야기 A안 리포트 (11/30, D123) — 맨 위 신호·결론 한 줄·심심이가 한 일 + 할머니 홈과 같은 칸 5개.

저장하지 않고 읽을 때 계산한다(services/weekly.changes 와 같은 방법) — 지난 주를 볼 때도 그 주 기준이다.
신호는 코드가 정한다(AI 아님). 결론 한 줄·요약·낱말·여쭐 질문은 일요일 주간 AI 가 만든 것(weekly_summaries.report)을
쓰고, 그때 본 신호와 지금 신호가 다르거나 없으면 규칙 문장을 쓴다.
칸: 심심이와 대화(오늘 사진 MEMORY + 잡담 CHAT) · 일기 · 가족 소식 · 사진첩(ALBUM) · 내 마음.
한 대화를 두 칸에서 세지 않는다.
비교 기준은 바로 앞 WEEKLY_BASE_WEEKS(2)주 — 그 주들이 가족방이 생긴 뒤일 때만.
비교 막대(cmp)는 앞 주가 1주만 있어도 그 주와 견줘 보여 준다(2주째부터). 칸 표시·신호는 2주가 다 차야 한다.
어르신이 하신 말 원문은 넣지 않는다(여쭤보기 답은 가족이 부탁한 것이라 예외, D123). 점수도 넣지 않는다 (NFR-DE-003).
"""

from collections import Counter
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import select

from app.ai import news as news_ai
from app.config import (
    TZ,
    WEEKLY_BASE_WEEKS,
    WEEKLY_DAYS_GAP,
    WEEKLY_HOUR,
    WEEKLY_MOOD_LOW_DAYS,
    WEEKLY_TALK_SHORT,
    today_kst,
)
from app.models import (
    ELDER_SPOKE,
    CareDay,
    Diary,
    FamilyAsk,
    FamilyRoom,
    MoodCheck,
    Notification,
    Photo,
    TalkSession,
    UrgentAlert,
    WeeklySummary,
)
from app.routers.diaries import _member_names
from app.routers.mood import LEVELS, RESULTS
from app.services.care import ASK_NAMES, private_check, shareable

TREND_WEEKS = 6  # 6주 흐름 (말 길이·좋았던 날)
MOOD_CARE_DAYS = 3  # 속상·쓸쓸한 날이 이만큼이면 '살펴봐요' (WEEKLY_MOOD_LOW_DAYS 2일은 '지켜봐요')
SAME_WORRY = 2  # 같은 걱정(돌봄 일지 주제)을 이만큼 들은 주는 '지켜봐요'
DAYS = "월화수목금토일"
# 결론 한 줄의 규칙 문장 — AI 문장이 없거나 신호가 바뀌었을 때 (reasons 맨 앞 것)
TOPIC_LINE = {
    "SLEEP": "잠을 잘 못 주무신대요.",
    "APPETITE": "입맛이 없으시대요.",
    "LONELY": "쓸쓸하시대요.",
    "ENERGY": "기운이 없으시대요.",
    "INTEREST": "요즘 재미가 없으시대요.",
    "MOOD": "마음이 가라앉으셨대요.",
}
LINES = {
    "BODY": "몸이 불편하다고 하신 날이 있었어요.",
    "RISK": "힘든 말씀을 하신 날이 있었어요.",
    "CHECK_HARD": "마음 체크에서 많이 힘드신 것 같았어요.",
    "MOOD_LOW": "속상하거나 쓸쓸한 날이 많았어요.",
    "TALK_SHORT": "대답이 평소보다 짧아지셨어요.",
    "TALK_FEWER": "이야기 나눈 날이 줄었어요.",
    "QUIET": "일주일 동안 심심이와 이야기를 못 나누셨어요.",
}
CALM_LINE = "평소처럼 잘 지내셨어요."
NEW_LINE = "아직 이야기를 나누기 전이에요."  # 그 주 중간에 생긴 방이 아무 기록도 없을 때 (12/3)
CHECK_NAME = {
    "PHQ8": "마음 체크",
    "PHQ9": "마음 체크",
    "UCLA3": "외로움 체크",
    "GAD7": "걱정 체크",
    "SMCQ": "기억력 체크",
}
SAID = {"OK": "괜찮다고 하셨어요", "SAME": "여전하시대요", "DENY": "그런 적 없다고 하셨어요"}  # 안부에 하신 답
NOTICE_DID = {"MOOD_LOW_2D": "가족께 안부 전화 알림을 보냈어요", "NO_RECORD_2D": "기록이 없어 가족께 알렸어요"}


def bounds(week: date) -> tuple[datetime, datetime]:
    """집계 창 — 앞 일요일 19시 ~ 그 주 일요일 19시 (D19, services/weekly.window 와 같다)."""
    end = datetime.combine(week + timedelta(days=6), time(WEEKLY_HOUR), tzinfo=TZ)
    return end - timedelta(days=7), end


def _day(at: datetime, week: date) -> int:
    """그 주 월요일부터 며칠째(0~6). 창이 앞 일요일 19시부터라 그 저녁은 월요일(0)로 센다."""
    return min(max((at.astimezone(TZ).date() - week).days, 0), 6)


def _talk(db, room_id: int, week: date) -> dict[str, Any]:
    """심심이와 대화 칸 — 오늘 사진(MEMORY)·잡담(CHAT). 비밀 부탁 대화는 이야기한 날·양으로만 센다 (D55 ③)."""
    start, end = bounds(week)
    rows = db.scalars(
        select(TalkSession).where(
            TalkSession.room_id == room_id,
            TalkSession.kind.in_(("MEMORY", "CHAT")),
            TalkSession.started_at >= start,
            TalkSession.started_at < end,
            ELDER_SPOKE,
        )
    ).all()
    per_day, words, turns = [0] * 7, 0, 0
    for s in rows:
        said = [t for t in s.turns if t.get("speaker") == "ELDER"]
        per_day[_day(s.started_at, week)] += len(said)
        if not s.private_flag:
            turns += len(said)
            words += sum(len(t.get("text", "").split()) for t in said)
    return {
        "sessions": len(rows),
        "days": len({_day(s.started_at, week) for s in rows}),
        "per_day": per_day,  # 요일별 어르신 말 수 — 화면이 막대 높이로
        "avg_words": round(words / turns, 1) if turns else None,  # 한 번에 하신 말(어절)
        "photos": len({s.photo_id for s in rows if s.photo_id}),
    }


def _diaries(db, room_id: int, week: date, author: str) -> list[Diary]:
    start, end = bounds(week)
    return db.scalars(
        select(Diary)
        .where(
            Diary.room_id == room_id,
            Diary.author_type == author,
            Diary.status == "POSTED",
            Diary.posted_at >= start,
            Diary.posted_at < end,
        )
        .order_by(Diary.posted_at, Diary.diary_id)
    ).all()


def _moods(diaries: list[Diary], week: date) -> list[str | None]:
    """요일별 일기 기분 — 하루에 여러 편이면 마지막 것 (services/weekly.build 와 같다)."""
    out: list[str | None] = [None] * 7
    for d in diaries:
        out[_day(d.posted_at, week)] = d.mood
    return out


def _avg(values: list[float]) -> float:
    return round(sum(values) / len(values), 1)


def _tag(tone: str, text: str) -> dict[str, str]:
    return {"tone": tone, "text": text}


def signal(db, room_id: int, week: date) -> dict[str, Any]:
    """맨 위 신호 (코드가 정함) — {level, line(규칙 문장), tags(칸 표시), weeks, talks, diaries}.

    살펴봐요(care): 급한 알림 · 마음 체크 '많이 힘드신' · 속상·쓸쓸 3일 이상
    지켜봐요(watch): 같은 걱정 2번 이상 · 대답 길이가 지난 2주의 70% 미만 · 대화한 날 2일 이상 줄어듦 · 속상·쓸쓸 2일
    """
    room = db.get(FamilyRoom, room_id)
    start, end = bounds(week)
    born = room.created_at.astimezone(TZ).date()
    weeks = [week - timedelta(weeks=n) for n in range(TREND_WEEKS - 1, -1, -1)]
    # 가족방이 생기기 전 주는 흐름·비교에 넣지 않는다 (보는 주는 늘 넣는다)
    weeks = [w for w in weeks if w == week or w + timedelta(days=6) >= born]
    talks = {w: _talk(db, room_id, w) for w in weeks}
    diaries = {w: _diaries(db, room_id, w, "ELDER") for w in weeks}
    base = [week - timedelta(weeks=n) for n in range(1, WEEKLY_BASE_WEEKS + 1)]
    has_base = all(w in talks for w in base)
    talk, moods = talks[week], _moods(diaries[week], week)
    reasons: list[tuple[str, str]] = []  # (level, 규칙 문장 열쇠) — 위에 쌓인 것이 결론 한 줄
    tags: dict[str, dict[str, str]] = {}

    kinds = db.scalars(
        select(UrgentAlert.kind).where(
            UrgentAlert.room_id == room_id, UrgentAlert.created_at >= start, UrgentAlert.created_at < end
        )
    ).all()
    reasons += [("care", k) for k, a in (("BODY", "BODY"), ("RISK", "MOOD")) if a in kinds]
    hard = db.scalar(
        select(MoodCheck.check_id).where(
            MoodCheck.room_id == room_id,
            MoodCheck.kind.in_(("PHQ8", "PHQ9")),
            MoodCheck.level == "HARD",
            MoodCheck.check_date >= week,
            MoodCheck.check_date <= week + timedelta(days=6),
        )
    )
    if hard:
        reasons.append(("care", "CHECK_HARD"))
        tags["mind"] = _tag("care", "많이 힘드신 것 같아요")
    low = sum(m in ("UPSET", "LONELY") for m in moods)
    if low >= MOOD_CARE_DAYS:
        reasons.append(("care", "MOOD_LOW"))
        tags["diary"] = _tag("care", "속상한 날이 많아요")
    elif low >= WEEKLY_MOOD_LOW_DAYS:
        reasons.append(("watch", "MOOD_LOW"))
        tags["diary"] = _tag("watch", f"속상한 날이 {low}일이에요")
    topics = Counter(
        db.scalars(
            select(CareDay.topic).where(
                CareDay.room_id == room_id,
                CareDay.care_date >= week,
                CareDay.care_date <= week + timedelta(days=6),
                CareDay.topic.is_not(None),
            )
        ).all()
    )
    worry = next((t for t, n in topics.most_common() if n >= SAME_WORRY), None)
    if worry:
        reasons.append(("watch", f"TOPIC:{worry}"))
    # 일주일 내내 대화(어느 종류든)·일기가 없으면 '평소처럼 잘'이 아니다 (12/3) — 쓰지 않으신 것도 신호.
    # 그 주 중간에 생긴 방은 아직 시작 전이라 신호 없이 NEW_LINE
    silent = not diaries[week] and not db.scalar(
        select(TalkSession.session_id)
        .where(
            TalkSession.room_id == room_id, TalkSession.started_at >= start, TalkSession.started_at < end, ELDER_SPOKE
        )
        .limit(1)
    )
    quiet = silent and born <= week
    if quiet:
        reasons.append(("watch", "QUIET"))
    if has_base:
        was_days = _avg([talks[w]["days"] for w in base])
        lens = [talks[w]["avg_words"] for w in base if talks[w]["avg_words"]]
        was_len = _avg(lens) if len(lens) == len(base) else None
        if was_len and talk["avg_words"] and talk["avg_words"] < was_len * WEEKLY_TALK_SHORT:
            reasons.append(("watch", "TALK_SHORT"))
            tags["talk"] = _tag("watch", "대답이 짧아졌어요")
        if was_days - talk["days"] >= WEEKLY_DAYS_GAP:
            reasons.append(("watch", "TALK_FEWER"))
            tags.setdefault("talk", _tag("watch", f"이야기 {round(was_days - talk['days'])}일 줄었어요"))
    # 살펴봐요 이유를 결론 한 줄로 먼저 — 쌓인 순서는 위급·마음 체크·기분·걱정·대화
    reasons.sort(key=lambda r: r[0] != "care")
    level = reasons[0][0] if reasons else "calm"
    key = reasons[0][1] if reasons else None
    calm = NEW_LINE if silent else CALM_LINE
    line = calm if key is None else TOPIC_LINE[key[6:]] if key.startswith("TOPIC:") else LINES[key]
    return {
        "level": level,
        "line": line,
        "key": key,  # 결론 한 줄의 까닭 (LINES 열쇠·'TOPIC:SLEEP'·None) — 어르신 내 마음 문장 틀 (D139)
        "silent": silent,
        "quiet": quiet,
        "tags": tags,
        "weeks": weeks,
        "talks": talks,
        "diaries": diaries,
    }


def build(db, row: WeeklySummary, latest: bool) -> dict[str, Any]:
    """WeeklyOut.report — 화면 WEEKLY_001 이 그대로 그린다. 숫자만 주고 칸 이름·단위는 화면이 붙인다.

    latest = 가장 최근 주 — 기다리는 여쭤보기·오늘 할 안부(예정)를 함께 싣는다.
    """
    room_id, week = row.room_id, row.week_start
    sig = signal(db, room_id, week)
    talks, diaries, weeks, tags = sig["talks"], sig["diaries"], sig["weeks"], sig["tags"]
    # 비교 막대는 있는 앞 주(최대 WEEKLY_BASE_WEEKS)로 2주째부터 보인다 — 숫자일 뿐이라.
    # '줄었어요'·'짧아졌어요' 같은 판단(signal)은 앞 주가 다 찰 때(3주째)부터다.
    base = [w for w in weeks if w < week][-WEEKLY_BASE_WEEKS:]
    talk, mine = talks[week], diaries[week]
    moods = _moods(mine, week)
    saved = row.report or {}
    # AI 한 줄은 그때 본 신호와 같을 때만 — 늦게 들어온 일기로 신호가 바뀌면 규칙 문장
    headline = saved.get("headline") if saved.get("level") == sig["level"] and saved.get("headline") else sig["line"]
    names = _member_names(db, room_id)

    # 가족 소식 (12/2 D129) — 새것 먼저. 한 줄은 올릴 때 AI 가 다듬은 것(ai/news), 없으면 쓴 글 첫 문장
    news = [
        {
            "who": names.get(d.author_user_id, "가족"),
            "text": d.news_line or news_ai.first_sentence(d.body),
            "date": d.posted_at.astimezone(TZ).date().isoformat(),
            "heard": d.elder_read_at is not None,
            "topic": d.news_topic,
        }
        for d in reversed(_diaries(db, room_id, week, "FAMILY"))
    ]
    topics = [t for t, _ in Counter(n["topic"] for n in news if n["topic"]).most_common(3)]
    heard = sum(n["heard"] for n in news)
    if news and heard * 2 < len(news):
        tags["news"] = _tag("watch", "덜 들으셨어요")

    start, end = bounds(week)
    albums = db.scalars(
        select(TalkSession)
        .where(
            TalkSession.room_id == room_id,
            TalkSession.kind == "ALBUM",
            TalkSession.started_at >= start,
            TalkSession.started_at < end,
            ELDER_SPOKE,
        )
        .order_by(TalkSession.started_at)
    ).all()
    pids = {a.photo_id for a in albums if a.photo_id}
    photos = {p.photo_id: p for p in db.scalars(select(Photo).where(Photo.photo_id.in_(pids)))} if pids else {}

    def photo_name(pid: int | None) -> str:
        p = photos.get(pid)
        if p is None:
            return "사진"
        year = p.taken_at.year if p.taken_at else p.taken_year
        return f"{f'{year} ' if year else ''}{p.caption or '옛날 사진'}"[:24]

    album = [
        {
            "title": photo_name(a.photo_id),
            "minutes": max(1, round((a.ended_at - a.started_at).total_seconds() / 60)) if a.ended_at else None,
            "date": a.started_at.astimezone(TZ).date().isoformat(),
            "photo_id": a.photo_id,
            # 12/2 시안 — 사진 카드의 작은 사진(지운 사진은 없음)과 그 대화의 회상 카드 요약(ai/memory_card, 11/27 부터)
            "photo_url": f"/api/media/{photos[a.photo_id].object_key}"
            if a.photo_id in photos and photos[a.photo_id].status == "ACTIVE"
            else None,
            "summary": (a.family_summary or None) if not a.private_flag else None,
        }
        for a in albums
    ]

    # 내 마음 — 체크 결과는 얼굴과 말로만 (11/23, 점수 없음). 기억력 놀이는 횟수만
    checks = db.scalars(
        select(MoodCheck)
        .where(
            MoodCheck.room_id == room_id,
            MoodCheck.check_date >= week,
            MoodCheck.check_date <= week + timedelta(days=6),
        )
        .order_by(MoodCheck.check_date, MoodCheck.check_id)
    ).all()
    mind = []
    for c in checks:
        if c.kind == "MEMGAME":
            continue
        face, title, _ = RESULTS["PHQ" if c.kind.startswith("PHQ") else c.kind][LEVELS.index(c.level)]
        mind.append(
            {
                "face": face,
                "name": CHECK_NAME[c.kind],
                "text": title,
                "date": c.check_date.isoformat(),
                "level": c.level,
            }
        )
    games = sum(c.kind == "MEMGAME" for c in checks)
    if games:
        mind.append({"face": "🧩", "name": "기억력 놀이", "text": f"{games}번 하셨어요", "date": None})

    # 12/2 판단과 다음 할 일 (D133) — 표 12줄·심심이가 할 일·추천·지난주 결과. 서로 불러 순환이라 여기서 부른다
    from app.services import weekly_agent

    return {
        **weekly_agent.build(db, room_id, week, sig, saved, latest, names),
        "letter": _letter(db, room_id, week, sig, headline, latest, names),
        "level": sig["level"],
        "headline": headline,
        "story": saved.get("story") or None,
        "keywords": saved.get("keywords") or [],
        "asks": saved.get("asks") or [],
        "log": _did(db, room_id, week, names, latest),
        "pending_ask": _waiting(db, room_id, names) if latest else None,
        "talk": {
            **talk,
            "cmp": {
                "days": [_avg([talks[w]["days"] for w in base]), talk["days"]],
                "words": [
                    _avg([talks[w]["avg_words"] for w in base]) if all(talks[w]["avg_words"] for w in base) else None,
                    talk["avg_words"],
                ],
            }
            if base
            else None,
            "trend": [{"week_start": w.isoformat(), "value": talks[w]["avg_words"]} for w in weeks],
            "tag": tags.get("talk"),
        },
        "diary": {
            "count": len(mine),
            "moods": moods,
            "good_days": moods.count("GOOD"),
            "cmp": [_avg([7 - _moods(diaries[w], w).count(None) for w in base]), 7 - moods.count(None)]
            if base
            else None,
            "hearts": sum(r.get("kind") != "REPLY" for d in mine for r in d.reactions),
            "replies": sum(r.get("kind") == "REPLY" for d in mine for r in d.reactions),
            "trend": [{"week_start": w.isoformat(), "value": _moods(diaries[w], w).count("GOOD")} for w in weeks],
            "tag": tags.get("diary"),
        },
        "news": {"items": news, "heard": heard, "topics": topics, "tag": tags.get("news")},
        # 사진첩 주제·한 문장은 일요일 주간 AI 가 만든 것(ai/weekly.album_of) — 그 전·실패면 빈 칸, 화면은 사진 목록만
        "album": {
            "items": album,
            "themes": (saved.get("album") or {}).get("themes") or [],
        },
        "mind": {"items": mind, "tag": tags.get("mind")},
    }


ALERT_SAID = {"BODY": "몸이 불편하다고 하셨어요", "MOOD": "힘든 말씀을 하셨어요"}
PARTS = ((5, "새벽"), (11, "아침"), (17, "낮"), (21, "저녁"), (24, "밤"))


def _letter(db, room_id: int, week: date, sig: dict, headline: str, latest: bool, names: dict[int, str]) -> dict:
    """맨 위 편지 (12/3 시안 목업_1203_주간이야기) — 대표 사진 한 장 + 신호 한 줄(평소가 아니면).

    대표 사진 = 그 주에 어르신이 가장 많이 말씀하신 사진(회상·사진첩 대화의 어르신 어절 수, 비밀 대화 뺌).
    신호 한 줄 = 급한 알림이 있었으면 '언제 무슨 일 · 누가 몇 분 뒤 연락', 아니면 결론 한 줄(headline),
    조용한 주는 '마지막 이야기 날'. 말씀 내용은 넣지 않는다(D15).
    """
    from app.services import alerts as alerts_svc

    start, end = bounds(week)
    words: Counter[int] = Counter()
    for pid, turns in db.execute(
        select(TalkSession.photo_id, TalkSession.turns).where(
            TalkSession.room_id == room_id,
            TalkSession.started_at >= start,
            TalkSession.started_at < end,
            TalkSession.photo_id.is_not(None),
            TalkSession.private_flag.is_(False),
            ELDER_SPOKE,
        )
    ):
        words[pid] += sum(len(t.get("text", "").split()) for t in turns if t.get("speaker") == "ELDER")
    photo = None
    for pid, _ in words.most_common():
        p = db.get(Photo, pid)
        if p is not None and p.status == "ACTIVE":
            photo = {"photo_id": pid, "url": f"/api/media/{p.object_key}"}
            break
    if sig["level"] == "calm":
        return {"photo": photo, "signal": None}
    alert = db.scalar(
        select(UrgentAlert)
        .where(UrgentAlert.room_id == room_id, UrgentAlert.created_at >= start, UrgentAlert.created_at < end)
        .order_by(UrgentAlert.alert_id.desc())
        .limit(1)
    )
    if alert is not None:
        at = alert.created_at.astimezone(TZ)
        part = next(name for h, name in PARTS if at.hour < h)
        said = "마음 체크에서 살펴봐야 할 답을 하셨어요" if alerts_svc.from_check(db, alert) else ALERT_SAID[alert.kind]
        if alert.acked_at:
            mins = max(1, round((alert.acked_at - alert.created_at).total_seconds() / 60))
            sub = f"{names.get(alert.acked_by, '가족')}님이 {mins}분 뒤 연락했어요"
        else:
            sub = "연락한 가족이 아직 없어요" if latest else "연락한 가족이 없었어요"
        return {"photo": photo, "signal": {"line": f"{'월화수목금토일'[at.weekday()]}요일 {part} {said}", "sub": sub}}
    sub = None
    if sig.get("quiet"):
        last = db.scalar(
            select(TalkSession.started_at)
            .where(TalkSession.room_id == room_id, TalkSession.started_at < start, ELDER_SPOKE)
            .order_by(TalkSession.started_at.desc())
            .limit(1)
        )
        if last is not None:
            d = last.astimezone(TZ)
            sub = f"마지막 이야기 {d.month}월 {d.day}일({'월화수목금토일'[d.weekday()]})"
    return {"photo": photo, "signal": {"line": headline, "sub": sub}}


def _waiting(db, room_id: int, names: dict[int, str]) -> dict[str, str] | None:
    """아직 여쭙지 않은 부탁 질문 (방마다 1개, uq_family_asks_room_waiting)."""
    ask = db.scalar(select(FamilyAsk).where(FamilyAsk.room_id == room_id, FamilyAsk.session_id.is_(None)))
    return {"question": ask.question, "who": names.get(ask.user_id, "가족")} if ask else None


def new_answers(db, room_id: int, user_id: int, week: date) -> list[dict[str, Any]]:
    """가장 최근 주 맨 위 '답이 왔어요' 카드 (12/10) — 이 가족이 아직 확인 안 한 여쭤보기 답, 새것 먼저.

    확인 = 그 답 알림(ASK_ANSWERED, link_id = ask_id)의 읽음이라 가족마다 따로 닫힌다. 그 주 창 시작부터 지금까지.
    답 글이 없을 때(비밀 부탁·거친 말·위급) urgent = 그 대화에 위급이 있었는지 — 화면이 '급한 알림을 확인해 주세요'.
    """
    start, _ = bounds(week)
    rows = db.execute(
        select(FamilyAsk, Notification.notification_id, TalkSession)
        .join(Notification, (Notification.link_id == FamilyAsk.ask_id) & (Notification.kind == "ASK_ANSWERED"))
        .join(TalkSession, TalkSession.session_id == FamilyAsk.session_id)
        .where(
            FamilyAsk.room_id == room_id,
            FamilyAsk.answered_at >= start,
            Notification.room_id == room_id,
            Notification.target_user_id == user_id,
            Notification.read_at.is_(None),
        )
        .order_by(FamilyAsk.answered_at.desc())
    ).all()
    names = _member_names(db, room_id) if rows else {}
    return [
        {
            "notification_id": nid,
            "who": names.get(ask.user_id, "가족"),
            "mine": ask.user_id == user_id,
            "question": ask.question,
            "answer": ask.answer,
            "urgent": ask.answer is None and (s.emotion_flag == "RISK" or any(t.get("urgent") for t in s.turns or [])),
            "date": ask.answered_at.astimezone(TZ).date().isoformat(),
        }
        for ask, nid, s in rows
    ]


def activities(db, room_id: int, week: date) -> list[tuple[datetime, str, str]]:
    """제안, 선택, 실제 참여를 기존 안부 행과 연결된 대화 턴으로 확인한다."""
    start, end = bounds(week)
    events = {}
    for row in db.scalars(
        select(CareDay).where(
            CareDay.room_id == room_id,
            CareDay.care_date.between(week, week + timedelta(days=6)),
        )
    ):
        for key, activity in row.numbers.get("activity_offers", {}).items():
            events[(key, "OFFER")] = (_start_activity(row.care_date), activity, "OFFER")
    for session in db.scalars(
        select(TalkSession)
        .where(
            TalkSession.room_id == room_id,
            TalkSession.started_at >= start - timedelta(days=1),
            TalkSession.started_at < end,
            TalkSession.private_flag.is_(False),
            TalkSession.turns[0].has_key("activity_offer"),
        )
        .order_by(TalkSession.started_at)
    ):
        first = session.turns[0]
        key = str(first["activity_offer"])
        activity = first["activity"]
        events.setdefault((key, "SELECT"), (session.started_at, activity, "SELECT"))
        for turn in session.turns:
            if turn.get("activity_participated"):
                at = datetime.fromisoformat(turn["created_at"])
                previous = events.get((key, "DONE"))
                if previous is None or at < previous[0]:
                    events[(key, "DONE")] = (at, activity, "DONE")
                break
    return [event for event in events.values() if start <= event[0] < end]


def _start_activity(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=TZ)


def _did(db, room_id: int, week: date, names: dict[int, str], latest: bool) -> list[dict[str, Any]]:
    """이번 주 심심이가 한 일 — 여쭌 안부와 답, 가족께 간 알림, 부탁받은 질문. 가장 최근 주면 할 일(예정)도."""
    start, end = bounds(week)
    out: list[tuple[datetime, str, bool]] = []
    care_events = {}
    for c in db.scalars(
        select(CareDay).where(CareDay.room_id == room_id, CareDay.asked_at >= start, CareDay.asked_at < end)
    ):
        if not shareable(c):
            if private_check(c) and not c.numbers.get("private_conversation"):
                line = (c.asked_at, "수다에서 안부를 여쭸어요", False)
                out.append(line)
                if c.numbers.get("chat_checkin"):
                    care_events[line] = "CHECK_IN"
            continue
        said = f" · {SAID[c.reaction]}" if c.reaction in SAID else ""
        line = (c.asked_at, f"{ASK_NAMES[c.topic]} 안부를 여쭸어요{said}", False)
        out.append(line)
        if c.numbers.get("chat_checkin"):
            care_events[line] = "CHECK_IN"
    # 가족에게는 실제로 함께한 결과만 한 줄 — 제안·선택 줄은 내부 기록 같아 뺀다 (12/3 사용자)
    done_lines = {
        "CHAT": "심심이랑 수다를 나눴어요",
        "FEELINGS": "마음 이야기를 나눴어요",
        "MEMORIES": "옛날 이야기를 같이 나눴어요",
        "ALBUM": "사진 보며 이야기를 나눴어요",
    }
    for at, activity, state in activities(db, room_id, week):
        if state == "DONE":
            line = (at, done_lines[activity], False)
            out.append(line)
            care_events[line] = "DONE"
    for at in db.scalars(
        select(UrgentAlert.created_at).where(
            UrgentAlert.room_id == room_id, UrgentAlert.created_at >= start, UrgentAlert.created_at < end
        )
    ):
        out.append((at, "가족께 급한 알림을 보냈어요", False))
    # 알림은 가족 한 사람마다 한 줄 — 같은 때 보낸 묶음(sent_at 이 같다)은 한 번
    sent = db.execute(
        select(Notification.kind, Notification.sent_at)
        .where(
            Notification.room_id == room_id,
            Notification.kind.in_(list(NOTICE_DID)),
            Notification.sent_at >= start,
            Notification.sent_at < end,
        )
        .distinct()
    ).all()
    out += [(at, NOTICE_DID[kind], False) for kind, at in sent]
    for ask in db.scalars(
        select(FamilyAsk).where(
            FamilyAsk.room_id == room_id, FamilyAsk.answered_at >= start, FamilyAsk.answered_at < end
        )
    ):
        answer = f" · “{ask.answer}”" if ask.answer else ""
        out.append((ask.answered_at, f"{names.get(ask.user_id, '가족')}님 질문을 여쭤봤어요{answer}", False))
    if latest:
        later = datetime.combine(today_kst(), time(23, 59), tzinfo=TZ)
        plan = db.scalar(
            select(CareDay).where(
                CareDay.room_id == room_id,
                CareDay.care_date == today_kst(),
                CareDay.topic.is_not(None),
                CareDay.asked_at.is_(None),
            )
        )
        if plan and shareable(plan):
            out.append((later, f"{ASK_NAMES[plan.topic]} 안부를 이어서 여쭐게요", True))
        if (waiting := _waiting(db, room_id, names)) is not None:
            out.append((later, f"{waiting['who']}님 질문을 다음 대화에서 여쭐게요", True))
    out.sort(key=lambda x: x[0])
    # 예정은 요일 대신 '곧' — 보는 주가 끝난 뒤의 날이라 그 주 요일과 섞이지 않게
    return [
        {
            "day": "곧" if nxt else DAYS[at.astimezone(TZ).weekday()],
            "text": text,
            "next": nxt,
            **({"care_event": care_events[(at, text, nxt)]} if (at, text, nxt) in care_events else {}),
        }
        for at, text, nxt in out
    ]
