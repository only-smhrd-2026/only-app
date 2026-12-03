"""주간 요약 AI-09 (#56, FR-FD-005·006, D62) — 한 주의 회상·잡담 대화에서 가족에게 전할 질문·답 카드를 고른다.
(잡담 D106 은 11/26 부터 넣는다 — D112)

summarize(db, room_id, week_start) 가 weekly_summaries 한 줄의 qa_list·notes·report·rule_check_passed·model_version
을 채운다.
report (D123) = 같은 호출에서 받은 결론 한 줄·요약·낱말·여쭐 질문 + 그때 코드가 본 신호(level) — 검사는 report_of.
집계(services/weekly.build) 뒤에 예약 작업이 부른다. AI 가 실패해도 예외를 내지 않고, AI 는 한 주에 한 번만 부른다.

- 모델에는 '질문 + 어르신 답' 쌍만 JSON 데이터로 준다 (D14). 모델은 쌍을 고르고(ref) 전달형 한 문장(answer)과
  어르신 말 그대로의 구절(quote)을 낸다. 질문은 모델이 쓰지 않는다 — 대화 원문(AI 턴)을 코드가 그대로 가져온다.
- 규칙 검사는 코드가 카드마다 한다(check). 걸린 카드만 버린다.
- 넣지 않는 대화: '가족에게 말하지 마'(private_flag, D55 ③), 기운 없음·위급(emotion_flag — 내용 없이
  CARE_LINE 한 줄, FR-FD-006), 일기 대화(이번 주 일기는 집계의 diaries 로 따로 보인다).
- 넣지 않는 답: 거친 말로 적힌 답(rude, D112),
  음성 인식 신뢰도 WEEKLY_STT_MIN 미만, SAID_MIN 자 미만('네'·'몰라'), 어제 이야기 질문에 한 답(사진
  이야기가 아님), 어르신이 '그런 말 안 했어'라고 하신 기억의 근거 답 (AI-07, D77).
- 로그에 어르신 말을 남기지 않는다 (D15) — 개수만.
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime, time, timedelta
from time import sleep
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import llm
from app.ai.schemas import BANNED_WORDS, WeeklyCard, WeeklyCards
from app.config import (
    TZ,
    WEEKLY_CARDS_MAX,
    WEEKLY_HOUR,
    WEEKLY_PAIRS_MAX,
    WEEKLY_RETRY_SEC,
    WEEKLY_STT_MIN,
    settings,
)
from app.models import ELDER_SPOKE, FamilyRoom, Photo, StoryFact, TalkSession, WeeklySummary

log = logging.getLogger("app.ai")

CARE_LINE = "전화 한 통 드려 보세요."  # 마음 알림(D55 ②)과 같은 말. 대화 내용은 넣지 않는다
CORRECTIONS_MAX = 2  # 한 주에 보이는 사진 바로잡기 카드 수 (FR-ME-009) — 질문·답 카드(WEEKLY_CARDS_MAX)와 따로 센다
SAID_MIN = 4  # 이보다 짧은 답은 카드 후보에서 뺀다
ANSWER_MAX = 60  # 전달형 한 문장의 글자 수
QUOTE_MIN = 4  # 근거 구절의 글자 수 (빈칸은 세지 않는다)


def _squeeze(text: str) -> str:
    """빈칸을 모두 뺀다 — 음성 인식 원문은 띄어쓰기가 들쭉날쭉해서 구절을 견줄 때는 글자만 본다."""
    return re.sub(r"\s+", "", text)


def pairs_of(sessions: list[TalkSession]) -> list[dict[str, Any]]:
    """대화 → 모델에 줄 질문·답 쌍. ref(a1, a2 …)는 모델이 근거를 가리키는 짧은 이름표."""
    pairs: list[dict[str, Any]] = []
    for session in sessions:
        first = session.turns[0] if session.turns else {}
        if first.get("activity_offer") or first.get("care_id"):
            continue  # 맞춤 돌봄 대화는 가족용 인용이나 기억으로 옮기지 않는다.
        by_no = {turn.get("turn_no"): turn for turn in session.turns}
        for turn in session.turns:
            said = " ".join(str(turn.get("text", "")).split())
            asked = by_no.get(turn.get("reply_to_turn_no"))
            confidence = turn.get("stt_confidence")
            # 거친 말로 적힌 답(D112)은 가족 카드·이야기 기억에 쓰지 않는다
            if turn.get("speaker") != "ELDER" or not asked or len(said) < SAID_MIN or turn.get("rude"):
                continue
            if asked.get("fact_id") or asked.get("care"):  # 어제 이야기(D77)·오늘의 안부에 한 답 — 사진 이야기가 아니다
                continue
            if confidence is not None and confidence < WEEKLY_STT_MIN:  # 잘못 들은 말을 가족에게 전하지 않는다
                continue
            pairs.append(
                {
                    "photo_id": session.photo_id,
                    "date": session.started_at.astimezone(TZ).date().isoformat(),
                    "question": str(asked.get("text", "")),
                    "said": said,
                    "session_id": str(session.session_id),
                    "turn_no": turn.get("turn_no"),
                    "kind": session.kind,
                }
            )
    # ponytail: 쌍이 상한을 넘으면 긴 답부터 남긴다(구체적인 이야기일수록 길다). 날짜별로 고르게 뽑아야 하면 여기서
    longest = sorted(range(len(pairs)), key=lambda i: -len(pairs[i]["said"]))[:WEEKLY_PAIRS_MAX]
    return [{"ref": f"a{n}", **pairs[i]} for n, i in enumerate(sorted(longest), 1)]


def check(cards: list[WeeklyCard], pairs: list[dict[str, Any]]) -> list[tuple[dict[str, Any], str]]:
    """모델이 낸 카드 중 규칙을 지킨 것만 (근거 쌍, 전달형 문장)으로 돌려준다 (FR-FD-006).

    걸린 카드는 그 카드만 버린다 — 다시 쓰게 하지 않는다. 구절(quote)이 원문에 있다는 것은
    '그 말을 하셨다'까지만 보장한다. 전달형 문장이 뜻을 바꾸는 것은 여기서 못 잡는다.
    """
    by_ref = {pair["ref"]: pair for pair in pairs}
    passed: dict[str, tuple[dict[str, Any], str]] = {}
    for card in cards:
        pair = by_ref.get(card.ref)
        answer, quote = " ".join(card.answer.split()), _squeeze(card.quote)
        if (
            pair is None  # 근거가 된 답이 없다
            or card.ref in passed  # 같은 답으로 두 장
            or len(quote) < QUOTE_MIN
            or quote not in _squeeze(pair["said"])  # 어르신이 하지 않은 말
            or not 0 < len(answer) <= ANSWER_MAX
            or not answer.rstrip(" .!~").endswith("요")  # 전달형 어미
            or any(word in answer + pair["question"] for word in BANNED_WORDS)
        ):
            continue
        passed[card.ref] = (pair, answer)
    return list(passed.values())[:WEEKLY_CARDS_MAX]


THEMES_MAX = 3  # 사진첩 주제 수 — 사진 한 장에 하나 (D129)
THEME_TITLE_MAX = 14
THEME_TEXT_MAX = 50
HEADLINE_MAX = 30  # 결론 한 줄 (D123)
STORY_MAX = 80  # 이번 주 이야기 요약
KEYWORD_MAX = 10  # 자주 나온 이야기 낱말 하나
ASK_MAX = 40  # 여쭤볼 질문 하나 (family_asks.question 은 60)


def report_of(out: WeeklyCards, pairs: list[dict[str, Any]], level: str) -> dict[str, Any]:
    """맨 위 보고 칸들의 규칙 검사 (D123) — 걸린 칸만 비운다. level 은 그때 코드가 본 신호(services/weekly_report).

    낱말은 어르신 답(said)에 글자 그대로 있어야 한다. 한 줄·요약·질문은 금지어·길이·어미만 본다
    — 뜻이 맞는지는 못 잡는다.
    """
    said = _squeeze(" ".join(pair["said"] for pair in pairs))

    def clean(text: str, limit: int, ending: str) -> str:
        text = " ".join(text.split())
        ok = 0 < len(text) <= limit and text.rstrip(" .!~").endswith(ending)
        return text if ok and not any(word in text for word in BANNED_WORDS) else ""

    keywords = [k for k in dict.fromkeys(" ".join(k.split()) for k in out.keywords) if 0 < len(k) <= KEYWORD_MAX]
    asks = [a for a in (clean(a, ASK_MAX, "?") for a in out.asks) if a]
    return {
        "level": level,
        "headline": clean(out.headline, HEADLINE_MAX, "요"),
        "story": clean(out.story, STORY_MAX, "요"),
        "keywords": [k for k in keywords if _squeeze(k) in said and not any(w in k for w in BANNED_WORDS)][:3],
        "asks": list(dict.fromkeys(asks))[:2],
    }


def _for_model(pair: dict[str, Any], photo_tags: dict[int, str]) -> dict[str, Any]:
    """모델에 줄 쌍 — ref·question·said, 사진첩 답이면 사진 이름표(photo)도."""
    out = {key: pair[key] for key in ("ref", "question", "said")}
    if pair["kind"] == "ALBUM" and pair["photo_id"] in photo_tags:
        out["photo"] = photo_tags[pair["photo_id"]]
    return out


def album_of(out: WeeklyCards, pairs: list[dict[str, Any]], photo_urls: dict[int, str]) -> dict[str, Any]:
    """사진첩 칸 (12/2 D129) — 사진 한 장마다 이야기 주제의 규칙 검사. 걸린 주제·칸만 버린다.

    주제 하나 = 사진 한 장: 여러 사진에 걸친 주제는 버린다 — 실제 AI 가 다른 사진 이야기를 한 사건처럼 섞어서(12/2 확인,
    사용자 결정). 사진은 모델이 고른 ref 로 코드가 붙인다. 구절은 그 주제 답 원문에 글자 그대로 있어야 하고, 아니면
    구절만 비운다. 주제 이름·문장은 길이·어미·금지어만 본다 — 한 사진 안에서 뜻이 바뀐 것은 못 잡는다.
    """
    by_ref = {pair["ref"]: pair for pair in pairs if pair.get("kind") == "ALBUM"}
    used: set[str] = set()
    themes: list[dict[str, Any]] = []
    for theme in out.themes:
        refs = [ref for ref in dict.fromkeys(theme.refs) if ref in by_ref and ref not in used]
        title, text = " ".join(theme.title.split()), " ".join(theme.text.split())
        photo_ids = {by_ref[ref]["photo_id"] for ref in refs}
        if (
            not refs
            or len(photo_ids) != 1
            or not 0 < len(title) <= THEME_TITLE_MAX
            or not 0 < len(text) <= THEME_TEXT_MAX
            or not text.rstrip(" .!~").endswith("요")
            or any(word in title + text for word in BANNED_WORDS)
        ):
            continue
        used.update(refs)
        quote = " ".join(theme.quote.split())
        said = [_squeeze(by_ref[ref]["said"]) for ref in refs]
        if len(_squeeze(quote)) < QUOTE_MIN or not any(_squeeze(quote) in s for s in said):
            quote = ""
        (photo_id,) = photo_ids
        themes.append({"title": title, "text": text, "quote": quote, "photo": photo_urls.get(photo_id)})
    return {"themes": themes[:THEMES_MAX]}


def _fixes(db: Session, room_id: int, end: datetime) -> list[dict[str, Any]]:
    """이 주에 새로 알게 된 사진 바로잡기 카드 (FR-ME-009) — "이 사진은 고사리 다듬는 거래요."

    새벽 작업(ai/story)이 뽑아 규칙 검사를 마친 문장을 그대로 쓴다 — AI 를 다시 부르지 않는다.
    뽑힌 때(created_at)로 주를 가른다: 일요일 대화의 정정은 월요일 새벽에 뽑혀 다음 주 이야기에 실린다.
    """
    facts = db.scalars(
        select(StoryFact)
        .where(
            StoryFact.room_id == room_id,
            StoryFact.kind == "CORRECTION",
            StoryFact.is_active.is_(True),
            StoryFact.created_at >= end - timedelta(days=7),
            StoryFact.created_at < end,
        )
        .order_by(StoryFact.fact_id)
    ).all()
    cards: list[dict[str, Any]] = []
    for fact in facts:
        session = db.get(TalkSession, fact.session_id)
        by_no = {turn.get("turn_no"): turn for turn in session.turns}
        asked = by_no.get(by_no.get(fact.source_turn_no, {}).get("reply_to_turn_no"))
        if not asked or session.private_flag or any(word in str(asked.get("text", "")) for word in BANNED_WORDS):
            continue
        cards.append(
            {
                "photo_id": session.photo_id,
                "photo_url": None,  # summarize 가 채운다
                "date": session.started_at.astimezone(TZ).date().isoformat(),
                "question": str(asked.get("text", "")),
                "answer": fact.fact_text,
                "session_id": str(session.session_id),
                "source_turns": [fact.source_turn_no],
            }
        )
    return cards[:CORRECTIONS_MAX]


def _call_once_more(data: dict[str, Any]) -> WeeklyCards | None:
    """주간 카드 AI. API 오류·시간 초과면 WEEKLY_RETRY_SEC 쉬었다 한 번 더
    (11/26 — 일요일 한 번뿐이라 잠깐의 429·과부하로 그 주 카드가 통째로 빠지지 않게).
    모델이 답했는데 못 쓴 것(LlmRefused)은 다시 해도 같아서 바로 포기. 실패면 None.

    ponytail: 한 번만 — 크레딧 부족처럼 오래가는 실패는 그 주 숫자만. 몇 시간 뒤 다시 하려면 예약 작업에 '다시 할 주' 칸
    """
    for attempt in (1, 2):
        try:
            return llm.call_json("weekly_summary", data, WeeklyCards)
        except llm.LlmRefused:
            return None
        except llm.LlmError:
            if attempt == 1:
                sleep(WEEKLY_RETRY_SEC)
    return None


def summarize(db: Session, room_id: int, week_start: date) -> None:
    """그 주 줄에 카드와 안부 한 줄을 채운다. 줄이 없거나 AI 를 이미 불렀으면(성공·실패 모두) 아무것도 하지 않는다."""
    row = db.scalar(
        select(WeeklySummary).where(WeeklySummary.room_id == room_id, WeeklySummary.week_start == week_start)
    )
    if row is None or row.model_version != "none":
        return
    end = datetime.combine(week_start + timedelta(days=6), time(WEEKLY_HOUR), tzinfo=TZ)  # 집계 창과 같다 (D19)
    sessions = db.scalars(
        select(TalkSession)
        .where(
            TalkSession.room_id == room_id,
            TalkSession.started_at >= end - timedelta(days=7),
            TalkSession.started_at < end,
            ELDER_SPOKE,
        )
        .order_by(TalkSession.started_at, TalkSession.session_id)
    ).all()
    # 기운 없음·위급 대화는 내용 없이 한 줄만. 비밀 부탁 대화는 위급일 때만 센다 (D55 ③)
    care = any(s.emotion_flag != "NONE" and (not s.private_flag or s.emotion_flag == "RISK") for s in sessions)
    # 회상·사진첩·잡담(11/26 사용자 '잡담도 가족이 보게') — 일기 대화는 그 주 일기로 따로 보인다
    pairs = pairs_of(
        [
            s
            for s in sessions
            if s.kind in ("MEMORY", "ALBUM", "CHAT") and not s.private_flag and s.emotion_flag == "NONE"
        ]
    )
    # 어르신이 '그런 말 안 했어'라고 하신 기억의 근거 답 — 잘못 들었을 수 있어 가족에게 전하지 않는다 (FR-AI-008, D77)
    denied = {
        (str(session_id), turn_no)
        for session_id, turn_no in db.execute(
            select(StoryFact.session_id, StoryFact.source_turn_no).where(
                StoryFact.room_id == room_id, StoryFact.is_active.is_(False)
            )
        )
    }
    fixes = _fixes(db, room_id, end)
    # 바로잡아 주신 답은 정정 카드로 따로 나가므로 질문·답 카드 후보에서는 뺀다 (같은 답이 두 번 보이지 않게)
    taken = denied | {(card["session_id"], card["source_turns"][0]) for card in fixes}
    pairs = [pair for pair in pairs if (pair["session_id"], pair["turn_no"]) not in taken]
    photo_ids = {item["photo_id"] for item in [*pairs, *fixes] if item["photo_id"]}
    photos = db.scalars(select(Photo).where(Photo.photo_id.in_(photo_ids), Photo.status == "ACTIVE")).all()
    photo_urls = {photo.photo_id: f"/api/media/{photo.object_key}" for photo in photos}
    for card in fixes:
        card["photo_url"] = photo_urls.get(card["photo_id"])
    honorific = db.get(FamilyRoom, room_id).elder_honorific
    # 맨 위 신호 (D123) — 코드가 정하고, AI 는 그 신호에 맞춰 결론 한 줄만 쓴다. 안에서 routers 를 읽어 여기서 불러온다
    from app.services.weekly_report import signal

    state = signal(db, room_id, week_start)
    report: dict[str, Any] = {"level": state["level"]}  # AI 를 안 부르거나 실패하면 화면이 규칙 문장을 쓴다
    db.commit()  # AI 를 기다리는 동안(최대 30초) DB 연결을 쥐지 않는다

    cards: list[dict[str, Any]] = []
    made = 0
    if pairs:  # 전할 답이 없는 주는 AI 를 부르지 않는다
        # 사진첩 답마다 사진 이름표(P1 …) — 다른 사진의 이야기를 한 사건으로 섞지 않게 (12/2 실제 AI 확인)
        album_photos = dict.fromkeys(p["photo_id"] for p in pairs if p["kind"] == "ALBUM" and p["photo_id"])
        photo_tags = {pid: f"P{n}" for n, pid in enumerate(album_photos, 1)}
        data = {
            "elder_honorific": honorific,
            "state": {"level": state["level"], "line": state["line"]},
            "pairs": [_for_model(pair, photo_tags) for pair in pairs],
            # 사진첩(ALBUM)에서 나눈 답 — 이것만 주제로 묶는다 (D129)
            "album_refs": [pair["ref"] for pair in pairs if pair["kind"] == "ALBUM"],
        }
        out = _call_once_more(data)
        if out is None:
            row.model_version = "failed"  # 그 주는 숫자만 보인다. 다시 부르지 않는다
            log.warning("weekly ai failed room=%s", room_id)
        else:
            made = len(out.cards)
            cards = [
                {
                    "photo_id": pair["photo_id"],
                    "photo_url": photo_urls.get(pair["photo_id"]),  # 지운 사진·사진 없는 대화는 None
                    "date": pair["date"],
                    "question": pair["question"],
                    "answer": answer,
                    "session_id": pair["session_id"],
                    "source_turns": [pair["turn_no"]],
                }
                for pair, answer in check(out.cards, pairs)
            ]
            row.qa_list = cards
            report = report_of(out, pairs, state["level"]) | {"album": album_of(out, pairs, photo_urls)}
            row.rule_check_passed = True  # 저장한 카드는 모두 규칙 검사를 통과한 것
            row.model_version = (settings.LLM_MODEL if settings.LLM_PROVIDER == "anthropic" else "mock")[:30]
    if fixes:  # 정정 카드는 전할 답이 없던 주·AI 가 실패한 주에도 보인다 — 새벽 작업이 이미 규칙 검사를 한 문장
        row.qa_list = fixes + cards
        row.rule_check_passed = True
    row.notes = {"lines": [CARE_LINE]} if care else None
    # 가족 부탁(D134 '계획에 넣기')은 주간 AI 가 다시 돌아도 남긴다 — AI 가 만든 칸이 아니다
    kept = (row.report or {}).get("requests")
    row.report = report | ({"requests": kept} if kept else {})
    db.commit()
    log.info(
        "weekly summarize room=%s pairs=%d made=%d kept=%d care=%s version=%s",
        room_id,
        len(pairs),
        made,
        len(cards),
        care,
        row.model_version,
    )


def fill_album(db: Session, room_id: int, week_start: date) -> bool:
    """사진첩 칸만 채운다 (12/2 — D129 전에 만든 주). 주간 AI 를 이미 불렀고 report 에 album 이 없는 주만.

    질문·답 카드·결론 한 줄은 그대로 두고 album 만 더한다. 사진첩 답이 없으면 빈 album 을 적어 다시 부르지 않는다.
    AI 가 실패하면 아무것도 적지 않는다(다시 돌리면 또 해 봄). 부르면 True.
    """
    row = db.scalar(
        select(WeeklySummary).where(WeeklySummary.room_id == room_id, WeeklySummary.week_start == week_start)
    )
    if row is None or row.model_version == "none" or "album" in (row.report or {}):
        return False
    end = datetime.combine(week_start + timedelta(days=6), time(WEEKLY_HOUR), tzinfo=TZ)
    sessions = db.scalars(
        select(TalkSession)
        .where(
            TalkSession.room_id == room_id,
            TalkSession.kind == "ALBUM",
            TalkSession.started_at >= end - timedelta(days=7),
            TalkSession.started_at < end,
            ELDER_SPOKE,
        )
        .order_by(TalkSession.started_at, TalkSession.session_id)
    ).all()
    denied = {
        (str(session_id), turn_no)
        for session_id, turn_no in db.execute(
            select(StoryFact.session_id, StoryFact.source_turn_no).where(
                StoryFact.room_id == room_id, StoryFact.is_active.is_(False)
            )
        )
    }
    pairs = [
        pair
        for pair in pairs_of([s for s in sessions if not s.private_flag and s.emotion_flag == "NONE"])
        if (pair["session_id"], pair["turn_no"]) not in denied
    ]
    album: dict[str, Any] = {"themes": []}
    if pairs:
        photo_ids = {pair["photo_id"] for pair in pairs if pair["photo_id"]}
        photos = db.scalars(select(Photo).where(Photo.photo_id.in_(photo_ids), Photo.status == "ACTIVE")).all()
        photo_urls = {photo.photo_id: f"/api/media/{photo.object_key}" for photo in photos}
        photo_tags = {pid: f"P{n}" for n, pid in enumerate(dict.fromkeys(p["photo_id"] for p in pairs), 1)}
        from app.services.weekly_report import signal

        state = signal(db, room_id, week_start)
        data = {
            "elder_honorific": db.get(FamilyRoom, room_id).elder_honorific,
            "state": {"level": state["level"], "line": state["line"]},
            "pairs": [_for_model(pair, photo_tags) for pair in pairs],
            "album_refs": [pair["ref"] for pair in pairs],
        }
        db.commit()  # AI 를 기다리는 동안 DB 연결을 쥐지 않는다
        out = _call_once_more(data)
        if out is None:
            log.warning("weekly album fill failed room=%s", room_id)
            return True
        album = album_of(out, pairs, photo_urls)
    row.report = {**(row.report or {}), "album": album}  # 새 dict 를 넣어야 JSONB 가 저장된다
    db.commit()
    log.info(
        "weekly album fill room=%s week=%s pairs=%d themes=%d", room_id, week_start, len(pairs), len(album["themes"])
    )
    return bool(pairs)
