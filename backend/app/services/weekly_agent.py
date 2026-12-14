"""주간 이야기 — 판단과 다음 할 일 (12/2 기업 멘토링 '숫자만 보여 주는 대시보드' → D133).

시안 설계자료/목업_1202_에이전트주간/합친안_3.html. weekly_report.build 가 부른다. 모두 코드가 정한다(AI 아님) —
AI 가 만든 것은 일요일 주간 AI 의 여쭐 질문(asks)과 story_facts 의 하실 일 문장만 그대로 옮긴다.
- rows: '이번 주 변화' 표 12줄 — 평소(바로 앞 2주 평균)·이번 주·상태(same·good·watch·care)·6주 흐름·쉬운 문장·기준
- plan: 심심이가 할 일 — 지금 코드가 실제로 하는 것만(안부 이어 여쭙기 D85 · 속상해하신 사진 쉬기·좋아하신 주제 사진
  더 자주 picks · 가족 부탁 질문 D123). 요일은 약속하지 않는다(안부는 그날 아침에 정해진다)
- recs: 심심이의 추천 — 안부 전화 → 어르신 일정 → 사진 올리기 → 소식 남기기 → 여쭤보기, WEEKLY_RECS 개까지
- results: 지난주에 한 일 — 지난주 plan·recs 를 같은 규칙으로 다시 세워 이번 주에 확인되는 것만
  (안부 답·사진·소식·여쭤보기 답)
새 기준(기분 좋았던 날·멈춤·소식·사진 없는 이야기·못 받은 급한 알림)은 표 줄 상태에만 쓴다 — 맨 위 신호는 signal 그대로.
어르신 말 원문은 넣지 않는다(여쭤보기 답은 가족이 부탁한 것이라 예외, D123). 사람 호칭·주제 이름만 쓴다.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select

from app.config import (
    CARE_ASK_MAX,
    CARE_BASE_DAYS,
    WEEKLY_BASE_WEEKS,
    WEEKLY_DAYS_GAP,
    WEEKLY_GOOD_DROP,
    WEEKLY_KIN_TALKS,
    WEEKLY_MOOD_LOW_DAYS,
    WEEKLY_NEWS_DROP,
    WEEKLY_RECS,
    WEEKLY_STOP_GAP,
    WEEKLY_TALK_SHORT,
    now_kst,
    today_kst,
)
from app.models import (
    ELDER_SPOKE,
    CareDay,
    FamilyAsk,
    FamilyRoom,
    MoodCheck,
    Photo,
    StoryFact,
    TalkSession,
    UrgentAlert,
)
from app.services import picks
from app.services.care import ASK_NAMES, shareable
from app.services.weekly_report import (
    DAYS,
    MOOD_CARE_DAYS,
    SAID,
    SAME_WORRY,
    _avg,
    _diaries,
    _moods,
    _waiting,
    activities,
    bounds,
)

# 사진 없는 이야기 (D133 — 사용자: '사람 호칭만') — 정해 둔 호칭을 말에서 세고 사진 설명(caption·people_note)과 맞춘다.
# ponytail: 낱말 끝 조사만 떼어 본다('딸기'는 안 걸림). 이름(순자·영희)은 못 센다 — 사진 설명과 맞출 길이 없어서
KIN = ("손주", "손자", "손녀", "아들", "딸", "며느리", "사위", "영감", "남편", "동생", "언니", "오빠", "누나", "형님")
JOSA = sorted(
    ("이", "가", "은", "는", "을", "를", "도", "랑", "이랑", "하고", "한테", "에게", "네", "의", "들", "께", "만"),
    key=len,
    reverse=True,
)
WORRY = {"SLEEP": "잠", "APPETITE": "입맛", "LONELY": "쓸쓸함", "ENERGY": "기운", "INTEREST": "재미", "MOOD": "마음"}
CALL = {
    "SLEEP": "잠은 잘 주무시는지 여쭤보기",
    "APPETITE": "식사는 잘 하시는지 여쭤보기",
    "LONELY": "적적하지 않으신지 여쭤보기",
    "ENERGY": "기운은 좀 나시는지 여쭤보기",
    "INTEREST": "요즘 재미있는 일 여쭤보기",
    "MOOD": "마음은 좀 어떠신지 여쭤보기",
}
CHECK_WORD = {"USUAL": "평소", "DOWN": "가라앉음", "HARD": "힘듦"}
CHECK_SAID = {"DOWN": "요즘 조금 지치셨어요", "HARD": "요즘 많이 힘드셨군요"}  # mood RESULTS 제목
# (열쇠, 이름, 묶음, 단위, 기준 문장) — 화면 순서 그대로
ROWS = [
    ("alerts", "급한 알림", "안전", "번", "1번이라도 오면"),
    ("missed", "못 받은 급한 알림", "안전", "번", "1번이라도 30분 넘게 아무도 확인하지 못하면"),
    ("check", "마음 체크", "마음·기분", "", "'조금 지치셨어요'면 지켜봄, '많이 힘드셨군요'면 살펴봄"),
    ("low", "속상·쓸쓸한 날", "마음·기분", "일", f"{WEEKLY_MOOD_LOW_DAYS}일이면 지켜봄, {MOOD_CARE_DAYS}일이면 살펴봄"),
    ("good", "기분 좋았던 날", "마음·기분", "일", f"평소보다 {WEEKLY_GOOD_DROP}일 넘게 줄면"),
    ("worry", "같은 걱정", "잠·기운", "번", f"같은 걱정 {SAME_WORRY}번 이상"),
    ("days", "대화한 날", "말·대화", "일", f"평소보다 {WEEKLY_DAYS_GAP}일 이상 줄면"),
    ("words", "말씀 길이", "말·대화", "단어", f"평소의 {round(WEEKLY_TALK_SHORT * 100)}%보다 짧으면"),
    ("stops", "대화 중 멈춤", "말·대화", "번", f"평소보다 {WEEKLY_STOP_GAP}번 넘게 많으면"),
    ("heard", "소식 들으심", "가족 연결", "%", "절반 아래면"),
    ("news", "가족 소식", "가족 연결", "개", f"평소의 {round(WEEKLY_NEWS_DROP * 100)}% 아래면"),
    ("kin", "사진 없는 이야기", "가족 연결", "번", f"{WEEKLY_KIN_TALKS}번 넘게 말씀하셨는데 사진이 없으면"),
]


def kin_words(text: str) -> list[str]:
    """말 한 줄에서 사람 호칭만 — '손주가'·'딸네' → 손주·딸. '딸기'·'형편'은 안 걸린다."""
    out = []
    for token in text.split():
        word = token.strip(".,!?~…\"'“”‘’()")
        if word in KIN:
            out.append(word)
            continue
        cut = next((word[: -len(j)] for j in JOSA if word.endswith(j) and word[: -len(j)] in KIN), None)
        if cut:
            out.append(cut)
    return out


def _measure(db, room_id: int, week: date, talk: dict[str, Any], photos: list[Photo]) -> dict[str, Any]:
    """한 주의 숫자 — 표 12줄과 할 일 규칙이 같이 쓴다."""
    start, end = bounds(week)
    alerts = db.scalars(
        select(UrgentAlert.reminded_at).where(
            UrgentAlert.room_id == room_id, UrgentAlert.created_at >= start, UrgentAlert.created_at < end
        )
    ).all()
    check = db.scalar(
        select(MoodCheck.level)
        .where(
            MoodCheck.room_id == room_id,
            MoodCheck.kind.in_(("PHQ8", "PHQ9")),
            MoodCheck.check_date >= week,
            MoodCheck.check_date <= week + timedelta(days=6),
        )
        .order_by(MoodCheck.check_date.desc(), MoodCheck.check_id.desc())
        .limit(1)
    )
    moods = _moods(_diaries(db, room_id, week, "ELDER"), week)
    cares = db.scalars(
        select(CareDay)
        .where(CareDay.room_id == room_id, CareDay.care_date >= week, CareDay.care_date <= week + timedelta(days=6))
        .order_by(CareDay.care_date)
    ).all()
    cares = [c for c in cares if shareable(c)]
    worry = Counter(c.topic for c in cares if c.topic).most_common(1)
    sessions = db.scalars(
        select(TalkSession).where(
            TalkSession.room_id == room_id,
            TalkSession.kind.in_(("MEMORY", "CHAT", "ALBUM")),
            TalkSession.started_at >= start,
            TalkSession.started_at < end,
            ELDER_SPOKE,
        )
    ).all()
    # 멈춤은 표의 다른 대화 숫자(weekly_report._talk)처럼 오늘 사진·잡담만
    stops = sum(s.kind != "ALBUM" and s.end_reason in ("USER_STOP", "NO_RESPONSE") for s in sessions)
    # '가족에게 말하지 마' 대화의 말은 재료로 쓰지 않는다 (D55 ③)
    said = Counter(
        word
        for s in sessions
        if not s.private_flag and not (s.turns[0].get("activity_offer") or s.turns[0].get("care_id"))
        for t in s.turns
        if t.get("speaker") == "ELDER"
        for word in kin_words(str(t.get("text", "")))
    )
    shown = " ".join(f"{p.caption or ''} {p.people_note or ''}" for p in photos if p.uploaded_at < end)
    kin = next(((w, n) for w, n in said.most_common() if w not in shown), (None, 0))
    family = _diaries(db, room_id, week, "FAMILY")
    heard = sum(d.elder_read_at is not None for d in family)
    sad_photos = [
        s.photo_id
        for s in sessions
        if s.kind == "MEMORY"
        and s.photo_id
        and (s.emotion_flag == "RISK" or any(t.get("signal") == "SAD" for t in s.turns))
    ]
    return {
        "alerts": len(alerts),
        "missed": sum(r is not None for r in alerts),
        "check": check,
        "low": sum(m in ("UPSET", "LONELY") for m in moods),
        "good": moods.count("GOOD"),
        "worry": worry[0][1] if worry else 0,
        "worry_topic": worry[0][0] if worry else None,
        "days": talk["days"],
        "words": talk["avg_words"],
        "stops": stops,
        "news": len(family),
        "news_heard": heard,
        "heard": round(heard * 100 / len(family)) if family else None,
        "kin": kin[1],
        "kin_word": kin[0],
        "cares": cares,
        "sad_photos": sad_photos,
    }


def _state(key: str, m: dict[str, Any], base: list[dict[str, Any]]) -> str:
    """한 줄의 상태 same·watch·care (좋아짐은 _rows 가 앞 주와 견줘 붙인다). 평소가 필요한 줄은 앞 2주가 다 있어야."""
    now = m[key]
    if key in ("alerts", "missed"):
        return "care" if now else "same"
    if key == "check":
        # '조금 지치셨어요'(DOWN)도 변화 없는 항목에 숨기지 않는다 (12/3)
        return "care" if now == "HARD" else "watch" if now == "DOWN" else "same"
    if key == "low":
        return "care" if now >= MOOD_CARE_DAYS else "watch" if now >= WEEKLY_MOOD_LOW_DAYS else "same"
    if key == "worry":
        return "watch" if now >= SAME_WORRY else "same"
    if key == "heard":
        return "watch" if now is not None and now < 50 else "same"
    if key == "kin":
        return "watch" if now > WEEKLY_KIN_TALKS else "same"
    if len(base) < WEEKLY_BASE_WEEKS:
        return "same"
    was = [b[key] for b in base]
    if key == "words":
        return "watch" if now and all(was) and now < _avg(was) * WEEKLY_TALK_SHORT else "same"
    avg = _avg(was)
    if key == "good":
        return "watch" if avg - now > WEEKLY_GOOD_DROP else "same"
    if key == "days":
        return "watch" if avg - now >= WEEKLY_DAYS_GAP else "same"
    if key == "stops":
        return "watch" if now - avg > WEEKLY_STOP_GAP else "same"
    if key == "news":
        return "watch" if avg and now < avg * WEEKLY_NEWS_DROP else "same"
    return "same"


def _say(key: str, state: str, m: dict[str, Any], base: float | None) -> str | None:
    """펼치면 보이는 쉬운 문장 — 평소와 같으면 없다(화면이 '평소와 비슷해요')."""
    if state == "same":
        return None
    if state == "good":
        return "마음 체크가 지난번보다 나아졌어요." if key == "check" else "지난주보다 나아졌어요."
    n = m[key]
    # 고른 줄의 문장만 만든다 — 마음 체크는 숫자가 아니라서 다른 줄 문장을 미리 만들면 깨진다
    return {
        "alerts": lambda: f"급한 알림이 {n}번 있었어요.",
        "missed": lambda: f"급한 알림 {n}번을 30분 넘게 아무도 확인하지 못했어요.",
        "check": lambda: f"마음 체크에서 '{CHECK_SAID[n]}'가 나왔어요.",
        "low": lambda: f"일기에 속상하거나 쓸쓸하다고 하신 날이 {n}일이에요.",
        "good": lambda: f"'좋았어요'를 고르신 날이 평소보다 {round((base or 0) - n)}일 줄었어요.",
        "worry": lambda: f"{WORRY.get(m['worry_topic'], '같은')} 이야기를 {n}번 하셨어요.",
        "days": lambda: f"심심이와 이야기하신 날이 평소보다 {round((base or 0) - n)}일 적어요.",
        "words": lambda: "한 번에 하시는 말씀이 평소보다 짧아졌어요.",
        "stops": lambda: f"이야기하다 중간에 그만두신 게 {n}번이에요.",
        "heard": lambda: f"소식 {m['news']}개 중 {m['news_heard']}개를 들으셨어요.",
        "news": lambda: f"이번 주 가족 소식이 {m['news']}개예요.",
        "kin": lambda: f"{m['kin_word']} 이야기를 {n}번 하셨는데 {m['kin_word']} 사진이 없어요.",
    }[key]()


def _rows(metrics: dict[date, dict[str, Any]], week: date) -> list[dict[str, Any]]:
    """그 주의 표 12줄. metrics 는 가족방이 생긴 뒤 주만 있다."""

    def base_of(w: date) -> list[dict[str, Any]]:
        return [metrics[b] for n in range(1, WEEKLY_BASE_WEEKS + 1) if (b := w - timedelta(weeks=n)) in metrics]

    weeks = sorted(w for w in metrics if w <= week)
    m, base = metrics[week], base_of(week)
    prev = week - timedelta(weeks=1)
    out = []
    for key, name, group, unit, rule in ROWS:
        state = _state(key, m, base)
        if state == "same" and prev in metrics and _state(key, metrics[prev], base_of(prev)) != "same":
            state = "good"  # 지난주에 지켜보거나 살펴본 줄이 이번 주 평소로 — 좋아짐
        if key == "check":
            was = next((b["check"] for b in reversed(base) if b["check"]), None)
            shown = (CHECK_WORD.get(was), CHECK_WORD.get(m["check"]))
            trend = None
        else:
            vals = [b[key] for b in base]
            full = len(base) == WEEKLY_BASE_WEEKS and all(v is not None for v in vals)
            shown = (_avg(vals) if full else None, m[key])
            trend = [{"week_start": w.isoformat(), "value": metrics[w][key]} for w in weeks]
        out.append(
            {
                "key": key,
                "name": name,
                "group": group,
                "unit": unit,
                "base": shown[0],
                "now": shown[1],
                "state": state,
                "trend": trend,
                "say": _say(key, state, m, shown[0] if isinstance(shown[0], float) else None),
                "rule": rule,
                "links": [],
            }
        )
    return out


def _plan(db, room_id: int, week: date, m: dict[str, Any], latest: bool, names: dict[int, str]) -> list[dict]:
    """심심이가 할 일 — 지금 코드가 실제로 하는 것만. say = 맨 위 한 줄 뒤에 붙는 심심이 말."""
    out: list[dict[str, Any]] = []
    # ① 안부 이어 여쭙기 (D85) — '여전하다'고 하셨거나 같은 걱정이 2번. 닫힌 안부·다 여쭌 안부는 약속하지 않는다
    last = {c.topic: c for c in m["cares"] if c.topic}
    end_day = week + timedelta(days=6)
    asked = Counter(
        db.scalars(
            select(CareDay.topic).where(
                CareDay.room_id == room_id,
                CareDay.asked_at.is_not(None),
                CareDay.care_date > end_day - timedelta(days=CARE_BASE_DAYS),
                CareDay.care_date <= end_day,
            )
        ).all()
    )
    topic = next(
        (
            t
            for t, c in last.items()
            if (c.reaction == "SAME" or (t == m["worry_topic"] and m["worry"] >= SAME_WORRY))
            and c.reaction not in ("OK", "DENY")
            and asked[t] < CARE_ASK_MAX
        ),
        None,
    )
    if topic:
        why = (
            f"{ASK_NAMES[topic]} 안부에 '여전하다'고 하셨어요"
            if last[topic].reaction == "SAME"
            else f"{WORRY[topic]} 이야기를 {m['worry']}번 하셨어요"
        )
        out.append(
            {
                "kind": "CARE",
                "topic": topic,
                "text": f"{ASK_NAMES[topic]} 안부 다시 여쭙기",
                "when": "다음 대화",
                "why": why,
                "say": f"다음 대화에서 {ASK_NAMES[topic]} 안부를 다시 여쭤볼게요.",
                "rows": ["worry"],
            }
        )
    # ② 속상해하신 사진 쉬기 · ③ 좋아하신 주제 더 자주 — 오늘의 한 장 규칙(picks.learn) 그대로
    _, rest, liked = picks.learn(db, room_id, min(today_kst(), end_day))
    sad = next((p for p in m["sad_photos"] if p in rest), None)
    if sad:
        photo = db.get(Photo, sad)
        name = (photo.caption or "").strip()[:20] if photo else ""
        out.append(
            {
                "kind": "REST",
                "text": f"{name} 사진 당분간 쉬기" if name else "속상해하신 사진 당분간 쉬기",
                "when": "당분간",
                "why": "그 사진으로 이야기하다 속상해하셨어요",
                "say": "속상해하신 사진은 당분간 고르지 않을게요.",
                "rows": ["low"],
            }
        )
    if liked:
        tag = sorted(liked)[0]
        out.append(
            {
                "kind": "LIKED",
                "text": f"{tag} 사진 더 자주 고르기",
                "when": "매일",
                "why": f"{tag} 사진으로 평소보다 길게 이야기하셨어요",
                "say": f"{tag} 사진을 더 자주 골라 드릴게요.",
                "rows": ["words", "days", "stops"],
            }
        )
    # ④ 가족 부탁 질문 (D123) — 가장 최근 주만
    if latest and (waiting := _waiting(db, room_id, names)):
        out.append(
            {
                "kind": "ASKED",
                "text": f"{waiting['who']}님 질문 여쭙기",
                "when": "다음 대화",
                "why": f"‘{waiting['question']}’",
                "say": f"다음 대화에서 {waiting['who']}님 질문을 여쭤볼게요.",
                "rows": [],
            }
        )
    if not out:
        out.append(
            {
                "kind": "USUAL",
                "text": "오늘의 한 장으로 이야기 나누기",
                "when": "매일",
                "why": "평소처럼 이어 가요",
                "say": None,
                "rows": [],
            }
        )
    return out


def _recs(
    db, room_id: int, week: date, rows: dict[str, dict], m: dict[str, Any], plan: list[dict], extra: dict[str, Any]
) -> list[dict]:
    """심심이의 추천 — 정해 둔 순서로 WEEKLY_RECS 개까지. extra = {hon, asks(가장 최근 주·기다리는 질문 없을 때만)}."""
    out: list[dict[str, Any]] = []
    worry_on = rows["worry"]["state"] == "watch"
    care_row = next((rows[k] for k in ("alerts", "check", "low") if rows[k]["state"] == "care"), None)
    # 일주일 내내 이야기가 없던 주(12/3)도 안부 전화 — 표의 '대화한 날' 줄과 잇는다
    care_row = care_row or (rows["days"] if extra.get("quiet") else None)
    if worry_on or care_row:
        why = rows["worry"]["say"] if worry_on else care_row["say"]
        if any(p["kind"] == "CARE" for p in plan):
            why += " 심심이도 다음 대화에서 여쭤봐요."
        out.append(
            {
                "kind": "CALL",
                "title": CALL.get(m["worry_topic"], "안부 전화 드리기") if worry_on else "안부 전화 드리기",
                "why": why,
                "rows": ["worry"] if worry_on else [care_row["key"]],
            }
        )
    fact = db.scalar(
        select(StoryFact)
        .where(
            StoryFact.room_id == room_id,
            StoryFact.kind == "PLAN",
            StoryFact.is_active.is_(True),
            StoryFact.fact_date >= week,
            StoryFact.fact_date <= week + timedelta(days=6),
            # 행사 날짜는 모른다 — 말씀하신 지 7일이 넘으면 지난 일일 수 있어 추천하지 않는다 (12/3)
            StoryFact.fact_date >= today_kst() - timedelta(days=7),
        )
        .order_by(StoryFact.fact_date.desc(), StoryFact.fact_id.desc())
        .limit(1)
    )
    if fact:
        said = fact.fact_date
        out.append(
            {
                "kind": "PLAN",
                "title": f"{extra['hon']} 일정 챙겨드리기",
                "why": fact.fact_text,
                "note": f"{said.month}월 {said.day}일({DAYS[said.weekday()]})에 말씀하셨어요",
                "rows": [],
            }
        )
    if rows["kin"]["state"] == "watch":
        out.append(
            {"kind": "PHOTO", "title": f"{m['kin_word']} 사진 올리기", "why": rows["kin"]["say"], "rows": ["kin"]}
        )
    if rows["heard"]["state"] == "watch" or rows["news"]["state"] == "watch":
        why = (
            f"소식 {m['news']}개 중 {m['news'] - m['news_heard']}개를 아직 못 들으셨어요."
            if rows["heard"]["state"] == "watch"
            else rows["news"]["say"]
        )
        out.append({"kind": "NEWS", "title": "소식 하나 남기기", "why": why, "rows": ["heard", "news"]})
    if latest_activity := next(
        (activity for _, activity, state in sorted(activities(db, room_id, week), reverse=True) if state == "DONE"),
        None,
    ):
        if latest_activity in ("ALBUM", "MEMORIES") and not any(r["kind"] == "PHOTO" for r in out):
            out.append(
                {
                    "kind": "PHOTO",
                    "title": "추억 사진 올리기",
                    "why": "이번 주 옛날 이야기를 즐겁게 나누셨어요.",
                    "rows": [],
                }
            )
        elif latest_activity in ("CHAT", "FEELINGS") and not any(r["kind"] == "CALL" for r in out):
            out.append(
                {
                    "kind": "CALL",
                    "title": "안부 전화 드리기",
                    "why": "이번 주 심심이랑 수다를 나누셨어요.",
                    "rows": [],
                }
            )
    for q in extra["asks"]:
        out.append(
            {
                "kind": "ASK",
                "title": f"‘{q}’ 여쭤보기",
                "why": "누르시면 심심이가 다음 대화에서 대신 여쭤보고 답을 알려 드려요.",
                "question": q,
                "rows": [],
            }
        )
    if not out:  # 걸리는 줄이 없을 때(새 방 첫 주 등) 카드가 비지 않게 — 소식 남기기 하나 (D134)
        out.append(
            {
                "kind": "NEWS",
                "title": "소식 하나 남기기",
                "why": f"{extra['hon']} 화면에서 읽어 드려요.",
                "rows": ["news"],
            }
        )
    return out[:WEEKLY_RECS]


def _results(
    db,
    room_id: int,
    week: date,
    metrics: dict,
    plan: list[dict],
    recs: list[dict],
    names: dict[int, str],
    latest: bool = False,
) -> list[dict]:
    """지난주에 한 일 — 지난주 plan·recs 중 이번 주에 확인되는 것만 + 이번 주에 답을 들은 여쭤보기.

    가장 최근 주면 여쭤보기 답은 지금까지 — 주간 이야기를 보고 부탁한 질문은 다음 주에 답이 와서,
    다음 일요일까지 어디에도 안 보였다 (12/10). 맨 위 카드를 닫아도 여기 남는다."""
    start, end = bounds(week)
    m = metrics[week]
    prev = metrics.get(week - timedelta(weeks=1))
    out: list[dict[str, Any]] = []
    for p in plan:
        if p["kind"] != "CARE":
            continue
        got = [c for c in m["cares"] if c.topic == p["topic"] and c.asked_at]
        last = got[-1].reaction if got else None
        out.append(
            {
                "text": p["text"],
                "who": "심심이",
                "before": p["why"],
                "after": SAID.get(last, "여쭸어요") if got else "아직 못 여쭸어요",
                "state": "wait"
                if not got
                else "closed"
                if last in ("OK", "DENY")
                else "again"
                if last == "SAME"
                else "done",
            }
        )
    for r in recs:
        if r["kind"] == "PHOTO" and r["rows"]:
            word = r["title"].removesuffix(" 사진 올리기")
            found = db.scalar(
                select(Photo.photo_id)
                .where(
                    Photo.room_id == room_id,
                    Photo.status == "ACTIVE",
                    Photo.uploaded_at >= start,
                    Photo.uploaded_at < end,
                    Photo.caption.contains(word) | Photo.people_note.contains(word),
                )
                .limit(1)
            )
            out.append(
                {
                    "text": r["title"],
                    "who": "추천",
                    "before": "사진 없음",
                    "after": "올라왔어요" if found else "아직 없어요",
                    "state": "good" if found else "wait",
                }
            )
        elif r["kind"] == "NEWS" and prev:
            out.append(
                {
                    "text": r["title"],
                    "who": "추천",
                    "before": f"소식 {prev['news']}개",
                    "after": f"소식 {m['news']}개",
                    "state": "good" if m["news"] > prev["news"] else "weak",
                }
            )
    for ask in db.scalars(
        select(FamilyAsk)
        .where(
            FamilyAsk.room_id == room_id,
            FamilyAsk.answered_at >= start,
            FamilyAsk.answered_at < (max(end, now_kst()) if latest else end),
        )
        .order_by(FamilyAsk.answered_at)
    ):
        out.append(
            {
                "text": f"‘{ask.question}’ 여쭤보기",
                "who": f"{names.get(ask.user_id, '가족')}님 부탁",
                "before": "—",
                "after": f"“{ask.answer}”" if ask.answer else "답을 들었어요",
                "state": "done",
            }
        )
    return out


def build(
    db, room_id: int, week: date, sig: dict[str, Any], saved: dict[str, Any], latest: bool, names: dict[int, str]
) -> dict[str, Any]:
    """report 에 더할 칸 — rows·plan·recs·results·say(맨 위 한 줄 뒤 심심이 말)."""
    photos = db.scalars(select(Photo).where(Photo.room_id == room_id, Photo.status == "ACTIVE")).all()
    metrics = {w: _measure(db, room_id, w, sig["talks"][w], photos) for w in sig["weeks"]}
    room = db.get(FamilyRoom, room_id)
    hon = room.elder_honorific if room else "어르신"

    def week_of(w: date, now: bool, quiet: bool = False) -> tuple[list[dict], list[dict], list[dict]]:
        rows = _rows(metrics, w)
        if quiet:  # 일주일 내내 이야기가 없던 주 (12/3, signal 'QUIET') — 평소 값이 없어도 '대화한 날' 줄을 지켜봄으로
            days = next(r for r in rows if r["key"] == "days")
            days.update(state="watch", say="일주일 동안 심심이와 이야기를 못 나누셨어요.", rule="일주일 내내 없으면")
        plan = _plan(db, room_id, w, metrics[w], now, names)
        asks = (saved.get("asks") or []) if now and _waiting(db, room_id, names) is None else []
        extra = {"hon": hon, "asks": asks, "quiet": quiet}
        recs = _recs(db, room_id, w, {r["key"]: r for r in rows}, metrics[w], plan, extra)
        return rows, plan, recs

    rows, plan, recs = week_of(week, latest, sig.get("quiet", False))
    # 가족 부탁 (D134 '계획에 넣기') — 그 주에 저장된 주제마다 한 줄, 있으면 '평소처럼' 줄은 뺀다(가중은 picks)
    asked = [
        {
            "kind": "FAMILY",
            "text": f"{r['topic']} 사진 더 자주 고르기",
            "when": "매일",
            "why": f"{'·'.join(names.get(u, '가족') for u in r['user_ids'])}님이 부탁하셨어요",
            "say": None,
            "topic": r["topic"],
            "rows": [],
        }
        for r in saved.get("requests") or []
    ]
    if asked:
        plan = [p for p in plan if p["kind"] != "USUAL"] + asked
    by = {r["key"]: r for r in rows}
    for prefix, items in (("p", plan), ("r", recs)):
        for i, item in enumerate(items):
            item["id"] = f"{prefix}{i}"
            for key in item.pop("rows"):
                by[key]["links"].append(item["id"])
    prev = week - timedelta(weeks=1)
    # 앞 주가 없는 첫 주도 여쭤보기 답 줄은 싣는다 (12/10 — 첫 주에 부탁한 답이 안 보였다)
    _, prev_plan, prev_recs = week_of(prev, False) if prev in metrics else (None, [], [])
    results = _results(db, room_id, week, metrics, prev_plan, prev_recs, names, latest)
    return {
        "rows": rows,
        "plan": plan,
        "recs": recs,
        "results": results,
        "say": next((p["say"] for p in plan if p["say"]), None),
    }
