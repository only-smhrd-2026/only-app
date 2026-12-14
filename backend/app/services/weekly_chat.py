"""심심이에게 묻기 (12/2 D134, 시안 설계자료/목업_1202_에이전트주간/합친안_3.html 아래 묻기 창).

가족이 주간 이야기 화면에서 글로 묻는다. AI(prompts/weekly_chat.md)는 그 주 화면에 보이는 자료(WeeklyOut)만 받는다 —
대화 원문·'가족에게 말하지 마' 대화는 넣지 않는다. 대화는 저장하지 않고(묻는 사람만 봄), 하루 횟수만 센다.
할 일 약속은 AI 가 쓰지 않고 코드가 버튼(action)과 고정 문장으로만 붙인다:
- UNKNOWN → [여쭤보기 맡기기] (AI 가 다듬은 질문, POST /weekly/asks 가 받는다)
- REQUEST → 맞는 사진이 있으면 [계획에 넣기] (POST /weekly/requests), 없으면 [사진 올리기]
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

from app.ai import llm
from app.ai.schemas import WeeklyChat
from app.schemas.weekly import WeeklyOut
from app.services import picks

log = logging.getLogger(__name__)

LEVEL = {"calm": "평소와 같아요", "watch": "지켜봐요", "care": "살펴봐요"}
STATE = {"same": "평소", "good": "좋아짐", "watch": "지켜봄", "care": "살펴봄"}
# 근거 이름 — 표 줄 이름 + 화면 칸 이름. AI 가 이 밖의 이름을 쓰면 버린다
PARTS = ["그 주 요약", "심심이가 할 일", "심심이의 추천", "지난주에 한 일", "이야기 카드", "마음 체크", "가족 소식"]
FAILED = "지금은 답하기 어려워요. 잠시 뒤에 다시 물어 주세요."
REQUEST_TEXT = "부탁 알겠어요."
# 급한 알림·몸이 아프신 일은 어르신께 되묻지 않는다 (12/3 — "받으신 급한 알림은 무슨 일" 여쭤보기가 나왔음)
NO_ASK = ("알림", "위급", "응급", "아프", "아파", "다치", "넘어지", "쓰러", "병원")
ALERT_TEXT = "급한 알림은 알림 화면에서 볼 수 있어요. 걱정되시면 바로 전화해 보세요."

# 가장 최근 답이 내놓은 여쭐 질문·부탁 낱말 — 버튼을 누를 때 같은 것인지 본다. (방, 사람)마다 하나, 새로 물으면 바뀐다.
# ponytail: 프로세스 메모리(워커 1개 D9) — 서버를 다시 켜면 비어 버튼이 '다시 말해 주세요'가 된다. 오래 둘 거면 DB 로
drafts: dict[tuple[int, int], dict[str, str]] = {}


def _week_label(week: date) -> str:
    return f"{week.month}월 {['첫째', '둘째', '셋째', '넷째', '다섯째'][(week.day - 1) // 7]} 주"


def _shown(v: Any, unit: str) -> Any:
    return f"{v}{unit}" if isinstance(v, int | float) else v


def sources(out: WeeklyOut) -> list[str]:
    return [x["name"] for x in out.report.get("rows", [])] + PARTS


def context(out: WeeklyOut, hon: str) -> dict[str, Any]:
    """AI 에 주는 그 주 자료 — 화면에 보이는 것만."""
    r = out.report
    return {
        "hon": hon,
        "week": _week_label(out.week_start),
        "latest": out.next_week_start is None,
        "level": LEVEL[r["level"]],
        "headline": r["headline"],
        "story": r.get("story"),
        "keywords": r.get("keywords", []),
        "rows": [
            {
                "name": x["name"],
                "base": _shown(x["base"], x["unit"]),
                "now": _shown(x["now"], x["unit"]),
                "state": STATE[x["state"]],
                "say": x["say"],
                "rule": x["rule"],
            }
            for x in r.get("rows", [])
        ],
        "plan": [{"text": p["text"], "why": p["why"]} for p in r.get("plan", [])],
        "recs": [{"title": x["title"], "why": x["why"]} for x in r.get("recs", [])],
        "results": [
            {"text": x["text"], "before": x["before"], "after": x["after"], "state": x["state"]}
            for x in r.get("results", [])
        ],
        "cards": [{"date": c["date"], "question": c["question"], "answer": c["answer"]} for c in out.qa_list],
        "mind": [f"{m['date'] or ''} {m['name']}: {m['text']}".strip() for m in r["mind"]["items"]],
        "news": [{"who": n["who"], "text": n["text"], "heard": n["heard"]} for n in r["news"]["items"]],
        "sources": sources(out),
    }


def answer(
    db, room_id: int, user_id: int, out: WeeklyOut, hon: str, message: str, history: list[dict]
) -> dict[str, Any]:
    """답 한 번 — {kind, text, sources, action}. AI 가 실패하면 고정 문장."""
    data = context(out, hon) | {"history": history, "message": message}
    try:
        got = llm.call_json("weekly_chat", data, WeeklyChat)
    except llm.LlmError as e:  # LlmRefused 포함
        log.warning("weekly chat failed room=%s err=%s", room_id, type(e).__name__)
        return {"kind": "ANSWER", "text": FAILED, "sources": [], "action": None}
    action = None
    draft: dict[str, str] = {}
    if got.kind == "UNKNOWN" and any(w in message + (got.ask or "") for w in NO_ASK):
        got.ask = None  # 위급·몸 이야기는 여쭤보기 대신 알림 화면·전화로
        if any(w in message for w in ("알림", "위급", "응급")):
            got.text = ALERT_TEXT
    if got.kind == "UNKNOWN" and got.ask:
        draft["ask"] = got.ask
        action = {
            "kind": "ASK",
            "question": got.ask,
            "note": "누르시면 심심이가 다음 대화에서 대신 여쭤보고 답을 알려 드려요.",
        }
    elif got.kind == "REQUEST" and got.topic:
        got.text = REQUEST_TEXT  # 무엇을 하는지는 버튼 아래 고정 문장(note)만 — AI 약속은 쓰지 않는다
        topic = got.topic.strip()
        if picks.match_photos(db, room_id, topic):
            draft["topic"] = topic
            note = f"넣으시면 다음 주간 이야기 전까지 '오늘의 한 장'에서 {topic} 사진을 더 자주 골라요."
            action = {"kind": "PLAN", "topic": topic, "note": note}
        else:
            note = f"{topic} 사진이 아직 없어요. 올려 주시면 그 사진으로도 이야기를 나눠요."
            action = {"kind": "UPLOAD", "topic": topic, "note": note}
    drafts[(room_id, user_id)] = draft
    log.info("weekly chat room=%s kind=%s action=%s", room_id, got.kind, action and action["kind"])
    return {
        "kind": got.kind,
        "text": got.text,
        "sources": [s for s in got.sources if s in data["sources"]],
        "action": action,
    }
