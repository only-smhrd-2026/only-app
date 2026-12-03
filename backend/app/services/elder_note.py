"""어르신 '내 마음' 맨 위 — 심심이가 본 이번 주 (12/3, D139).

가족 주간 이야기와 같은 재료(weekly_report.signal·weekly_agent.build 의 plan·care_days)를
어르신 말투 문장 틀에 넣는다.
문장은 모두 코드가 고른다(AI 가 지어내지 않음). 단계 이름(평소와 같아요·지켜봐요·살펴봐요)·색은 쓰지 않는다.
- state: 요즘 상태 한 문장. 살펴봐요 주는 걱정을 말하지 않고 "요즘 ○○하다고 하셨지요."
- plan: 다음 주 약속 — 가족 '심심이가 할 일'과 같은 항목만(안부 다시 여쭙기·사진 주제).
  사진 쉬기·가족 질문은 말하지 않는다
- rows: 이야기한 날 · 걱정 주제를 들은 날 · 그 뒤로(D85 이어 여쭙기 답)
- recs: 준비한 도움 하나 — 어르신이 하신 일(행동) 기록으로만 고른다. 사진첩은 넘겨 본 기록이 없어 뺀다(D123)
비밀 부탁 대화(private_flag)의 내용은 넣지 않는다 — 이야기한 날·안부 주제(care.py 가 이미 뺌)만 쓴다 (D55 ③).
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import func, select

from app.config import TZ, now_kst, today_kst
from app.models import ELDER_SPOKE, CareDay, DailyPick, Diary, MoodCheck, TalkSession, WeeklySummary
from app.routers.diaries import _member_names
from app.routers.mood import memory_game
from app.services import weekly_agent, weekly_report
from app.services.care import shareable
from app.services.weekly import window

FIRST = "아직 함께한 날이 적어서, 다음 주부터 정리해 드릴게요."
CALM = "제가 보니 이번 주는 마음이 편안해 보이셨어요."
# 지켜봐요 — 그렇게 본 까닭(signal key)마다
WATCH = {
    "TOPIC:SLEEP": "제가 보니 요즘 잠을 조금 설치시는 것 같아요.",
    "TOPIC:APPETITE": "제가 보니 요즘 입맛이 조금 없으신 것 같아요.",
    "TOPIC:LONELY": "제가 보니 요즘 조금 적적하신 것 같아요.",
    "TOPIC:ENERGY": "제가 보니 요즘 기운이 조금 없으신 것 같아요.",
    "TOPIC:INTEREST": "제가 보니 요즘 재미있는 일이 조금 적으신 것 같아요.",
    "TOPIC:MOOD": "제가 보니 요즘 마음이 조금 가라앉으신 것 같아요.",
    "MOOD_LOW": "제가 보니 요즘 속상한 날이 조금 있으셨던 것 같아요.",
    "TALK_SHORT": "제가 보니 요즘 말씀이 조금 줄어드신 것 같아요.",
    "TALK_FEWER": "제가 보니 요즘 저랑 이야기하신 날이 조금 줄었어요.",
    "QUIET": "이번 주에는 저랑 이야기를 못 나눴어요.",
}
# 살펴봐요 — 걱정을 말하지 않고 하신 이야기만 (12/3 사용자)
CARE = {
    "BODY": "요즘 몸이 불편하다고 하셨지요.",
    "RISK": "요즘 마음이 무거우시다고 하셨지요.",
    "CHECK_HARD": "요즘 많이 힘드시다고 하셨지요.",
    "MOOD_LOW": "요즘 속상한 날이 많으셨다고 하셨지요.",
}
FACE = {"calm": "smile", "watch": "ask", "care": "ask"}
# 안부 주제 — 이야기 줄('○○ 이야기를 하셨어요')과 약속('다음에 또 ○○ 여쭤볼게요')
TOPIC = {
    "SLEEP": "잠",
    "APPETITE": "입맛",
    "LONELY": "적적하다는",
    "ENERGY": "기운 없다는",
    "INTEREST": "재미없다는",
    "MOOD": "마음이 가라앉는다는",
}
ASK = {
    "SLEEP": "잠은 어떠셨는지",
    "APPETITE": "식사는 잘 하셨는지",
    "LONELY": "적적하지 않으신지",
    "ENERGY": "기운은 좀 나시는지",
    "INTEREST": "요즘 재미있는 일이 있으신지",
    "MOOD": "마음은 좀 어떠신지",
}
REACT = {"OK": "좀 나아지셨다고", "SAME": "아직 그대로라고", "DENY": "괜찮다고"}  # care_days.reaction
DAYS_WORD = ("", "하루", "이틀", "사흘", "나흘", "닷새", "엿새", "이레")
CALL_ME = "언제든 저를 불러 주세요."  # 살펴봐요 주에 지킬 약속이 없을 때 — 코드가 하지 않는 일은 약속하지 않는다 (D133)

# 준비한 도움 후보 — 이미 있는 화면으로만 (12/3 확정 3)
RECS = {
    "MEMGAME": ("기억력 놀이 해 볼까요?", "/elder/mind/memory-game"),
    "NEWS": ("가족 소식 들어 보실래요?", "/elder/family-news"),
    "CHAT": ("저랑 잠깐 이야기해요", "/elder/chat"),
    "TODAY": ("오늘 사진 같이 볼까요?", "/elder/today"),
    "DIARY": ("오늘 일기 써 볼까요?", "/elder/diary"),
}
ORDER = list(RECS)  # 같은 조건이면 이 순서
FIT = {"TOPIC:SLEEP": "CHAT", "TOPIC:ENERGY": "CHAT", "TOPIC:LONELY": "NEWS", "TOPIC:MOOD": "NEWS"}  # 상태에 맞는 것
REC_DAYS = 14  # '지난 2주'
DONE = {"MEMGAME": "끝까지 하셨어요", "CHAT": "저랑 이야기하셨어요", "TODAY": "오늘 사진을 보셨어요"}
# 기억력 놀이는 오늘 권할 놀이 이름으로 (12/3 확정 4, 난이도는 말하지 않는다)
GAME_NAME = {"WORDS": "낱말 기억하기", "PAIRS": "짝 맞추기", "MISSING": "사라진 그림 찾기", "ORDER": "순서 기억하기"}


def _midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=TZ)


def _done(db, room_id: int, day: date) -> dict[str, list[date]]:
    """[day-REC_DAYS, day) 에 어르신이 끝까지 하신 날 — 종류마다. 가족 소식은 '들으신 것'이라 넣지 않는다."""
    start, end = _midnight(day - timedelta(days=REC_DAYS)), _midnight(day)
    out: dict[str, list[date]] = {k: [] for k in ("MEMGAME", "CHAT", "TODAY", "DIARY")}
    # 기억력 놀이는 끝까지 했을 때만 저장된다
    out["MEMGAME"] = list(
        db.scalars(
            select(MoodCheck.check_date).where(
                MoodCheck.room_id == room_id,
                MoodCheck.kind == "MEMGAME",
                MoodCheck.check_date >= day - timedelta(days=REC_DAYS),
                MoodCheck.check_date < day,
            )
        )
    )
    for kind, at in db.execute(
        select(TalkSession.kind, TalkSession.started_at).where(
            TalkSession.room_id == room_id,
            TalkSession.kind.in_(("CHAT", "MEMORY")),
            TalkSession.end_reason.in_(("COMPLETED", "LIMIT")),  # 끝까지 — 중간에 그만두신 것은 세지 않는다
            TalkSession.started_at >= start,
            TalkSession.started_at < end,
            ELDER_SPOKE,
        )
    ):
        out["CHAT" if kind == "CHAT" else "TODAY"].append(at.astimezone(TZ).date())
    out["DIARY"] = [
        at.astimezone(TZ).date()
        for at in db.scalars(
            select(Diary.posted_at).where(
                Diary.room_id == room_id,
                Diary.author_type == "ELDER",
                Diary.status == "POSTED",
                Diary.posted_at >= start,
                Diary.posted_at < end,
            )
        )
    ]
    return out


def _open(db, room_id: int, day: date, live: bool) -> dict[str, int]:
    """그날 권할 수 있는 것 (값 = 까닭에 쓰는 수). live=False(지난주 다시 계산)는 그날 끝 무렵 기준으로 어림한다."""
    out = {"MEMGAME": 1, "CHAT": 1}
    end = now_kst() if live else _midnight(day + timedelta(days=1))
    unread = db.scalar(
        select(func.count())
        .select_from(Diary)
        .where(
            Diary.room_id == room_id,
            Diary.author_type == "FAMILY",
            Diary.status == "POSTED",
            Diary.posted_at < end,
            (Diary.elder_read_at.is_(None)) | (Diary.elder_read_at >= end),
        )
    )
    if unread:
        out["NEWS"] = unread
    # ponytail: 지난날의 '오늘 사진 아직'은 그날 끝의 상태로 어림한다(본 시각을 남기지 않음)
    pick = db.scalar(select(DailyPick.status).where(DailyPick.room_id == room_id, DailyPick.pick_date == day))
    if pick == "PENDING":
        out["TODAY"] = 1
    wrote = db.scalar(
        select(Diary.diary_id)
        .where(
            Diary.room_id == room_id,
            Diary.author_type == "ELDER",
            Diary.status == "POSTED",
            Diary.posted_at >= _midnight(day),
            Diary.posted_at < end,
        )
        .limit(1)
    )
    if not wrote:
        out["DIARY"] = 1
    return out


def _why(kind: str, day: date, done: list[date], n: int, fit: str | None) -> str:
    """버튼 아래 까닭 한 줄 — 어르신 기록에서 나온 사실만."""
    if kind == "NEWS":
        return f"가족 소식이 {n}개 와 있어요"
    if fit:
        return f"요즘 {fit} 이야기를 하셨어요"
    if not done:
        return "한동안 안 하셨어요"
    if kind == "DIARY":
        return f"지난 2주에 일기를 {len(done)}번 쓰셨어요"
    when = "지난주에" if max(done) >= day - timedelta(days=7) else "지난 2주에"
    return f"{when} {DONE[kind]}"


def recs(db, room_id: int, day: date, key: str | None, live: bool = True, before: set[str] | None = None) -> list[dict]:
    """준비한 도움 하나 (12/3 확정 3, 12/3 오후 두 개 → 하나) — ① 상태에 맞는 것 ② 그 밖엔 지난주에 권하지 않은 것 중
    지난 2주 끝까지 많이 하신 것(같으면 오래 안 하신 것). 상태에 맞는 것은 지난주와 같아도 다시 권한다."""
    can = _open(db, room_id, day, live)
    done = _done(db, room_id, day)
    fit = FIT.get(key or "")
    fit = fit if fit in can else None
    last = {k: max(v) for k, v in done.items() if v}
    k = fit or min(
        can,
        key=lambda k: (k in (before or set()), -len(done.get(k, [])), last.get(k, date.min), ORDER.index(k)),
    )
    game = f"{GAME_NAME[memory_game(db, room_id)[0]]} 해 볼까요?" if live and k == "MEMGAME" else None
    topic = (key or "")[6:]
    return [
        {
            "kind": k,
            "label": game or RECS[k][0],
            "to": RECS[k][1],
            "why": _why(k, day, done.get(k, []), can[k], TOPIC.get(topic) if k == fit else None),
        }
    ]


def _plan(plan: list[dict], level: str) -> str | None:
    """다음 주 약속 — 가족 '심심이가 할 일'의 같은 항목을 어르신 말투로. 첫 항목 하나만."""
    for p in plan:
        if p["kind"] == "CARE":
            return f"다음에 또 {ASK[p['topic']]} 여쭤볼게요."
        if p["kind"] in ("LIKED", "FAMILY"):
            tag = p.get("topic") or p["text"].removesuffix(" 사진 더 자주 고르기")
            return f"다음 주에는 {tag} 이야기가 담긴 사진부터 골라 보여 드릴게요."
    return CALL_ME if level == "care" else None


def _rows(db, room_id: int, week: date, talk_days: int) -> list[dict]:
    rows = []
    if talk_days:
        rows.append({"kind": "chat", "text": f"{DAYS_WORD[talk_days]} 동안 저와 이야기하셨어요."})
    cares = db.scalars(
        select(CareDay)
        .where(
            CareDay.room_id == room_id,
            CareDay.care_date >= week,
            CareDay.care_date <= week + timedelta(days=6),
            CareDay.topic.is_not(None),
        )
        .order_by(CareDay.care_date)
    ).all()
    cares = [c for c in cares if shareable(c)]  # 비밀 대화에서 나온 안부는 빼기 (#339, weekly_agent 와 같다)
    if not cares:
        return rows
    topic = Counter(c.topic for c in cares).most_common(1)[0][0]
    mine = [c for c in cares if c.topic == topic]
    days = [f"{d.day}일" for d in sorted({c.heard_on or c.care_date for c in mine})[:3]]
    said = ("과 " if len(days) == 2 else ", ").join(days)
    rows.append({"kind": "talk", "text": f"{said}에 {TOPIC[topic]} 이야기를 하셨어요."})
    answered = [c for c in mine if c.asked_at and c.reaction in REACT]
    if answered:
        rows.append({"kind": "redo", "text": f"그래서 여쭤봤더니 {REACT[answered[-1].reaction]} 하셨어요."})
    return rows


def note(db, room_id: int) -> dict[str, Any]:
    """GET /api/elder/weekly-note — 가족 주간 이야기와 같은 주(가장 최근 주간 기록)."""
    row = db.scalar(
        select(WeeklySummary).where(WeeklySummary.room_id == room_id).order_by(WeeklySummary.week_start.desc()).limit(1)
    )
    week = row.week_start if row else window(now_kst())[2]
    sig = weekly_report.signal(db, room_id, week) if row else None
    if sig is None or (sig["silent"] and not sig["quiet"]):  # 기록이 아직 없거나 그 주 중간에 생긴 방
        return {"week_start": week, "week_end": week + timedelta(days=6), "face": "hello", "state": FIRST}
    level, key = sig["level"], sig["key"]
    state = {"calm": CALM, "watch": WATCH.get(key or "", CALM), "care": CARE.get(key or "", CARE["RISK"])}[level]
    names = _member_names(db, room_id)
    agent = weekly_agent.build(db, room_id, week, sig, row.report or {}, True, names)
    # 지난주 추천은 저장하지 않고 같은 함수로 다시 계산해 견준다 (12/3 확정 3)
    today = today_kst()
    prev_key = weekly_report.signal(db, room_id, week - timedelta(weeks=1))["key"]
    before = {r["kind"] for r in recs(db, room_id, today - timedelta(days=7), prev_key, live=False)}
    return {
        "week_start": week,
        "week_end": week + timedelta(days=6),
        "face": FACE[level],
        "state": state,
        "plan": _plan(agent["plan"], level),
        "rows": _rows(db, room_id, week, sig["talks"][week]["days"]),
        "recs": recs(db, room_id, today, key, before=before),
    }
