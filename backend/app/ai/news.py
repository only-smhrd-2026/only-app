"""가족 소식 한 줄 (12/2 D129) — 가족이 올린 일기를 주간 이야기 '가족 소식' 칸의 한 줄과 주제로 다듬는다.

가족 일기를 올리면 응답 뒤에(BackgroundTasks) 한 번 부른다. 실패하면 칸을 비워 두고 화면은 일기 첫 문장을 보인다.
- 모델에는 가족이 쓴 글만 JSON 데이터로 준다. 쓴 사람(딸·아들…)은 화면이 따로 붙여서 주지 않는다.
- 검사(check): 길이·'요' 어미·금지어, 주제는 NEWS_TOPICS 안에서만. 뜻이 바뀐 것(주어가 바뀜·지어낸 말)은 못 잡는다
  — 프롬프트 규칙과 eval 로 막는다.
- 로그에 글을 남기지 않는다 (D15) — id 만.
"""

from __future__ import annotations

import logging
import re

from app.ai import llm
from app.ai.schemas import BANNED_WORDS, NEWS_TOPICS, NewsLine
from app.db import SessionLocal
from app.models import Diary

log = logging.getLogger("app.ai")

LINE_MAX = 30  # 한 줄 글자 수 (칸은 40)
FIRST_MAX = 30  # AI 한 줄이 없을 때 보이는 첫 문장 글자 수


def check(out: NewsLine) -> tuple[str | None, str | None]:
    """모델 출력 → (한 줄, 주제). 걸린 칸만 None."""
    line = " ".join(out.line.split())
    ok = 0 < len(line) <= LINE_MAX and line.rstrip(" .!~").endswith("요") and not any(w in line for w in BANNED_WORDS)
    return (line if ok else None), (out.topic if out.topic in NEWS_TOPICS else None)


def first_sentence(body: str) -> str:
    """AI 한 줄이 없을 때 — 가족이 쓴 글의 첫 문장 그대로(길면 자르고 …)."""
    text = re.split(r"(?<=[.!?])\s+|\n", body.strip(), maxsplit=1)[0].strip()
    return text if len(text) <= FIRST_MAX else text[: FIRST_MAX - 1] + "…"


def make_line(diary_id: int) -> None:
    """가족 일기 한 줄을 채운다. 응답이 나간 뒤에 돌아서 새 DB 연결을 쓴다. 실패해도 예외를 내지 않는다."""
    with SessionLocal() as db:
        diary = db.get(Diary, diary_id)
        if diary is None or diary.author_type != "FAMILY" or diary.news_line:
            return
        body = diary.body
        db.commit()  # AI 를 기다리는 동안 DB 연결을 쥐지 않는다
        try:
            out = llm.call_json("news_line", {"body": body, "topics": list(NEWS_TOPICS)}, NewsLine)
        except llm.LlmError as e:  # LlmRefused 포함
            log.warning("news line failed diary=%s error=%s", diary_id, type(e).__name__)
            return
        diary.news_line, diary.news_topic = check(out)
        db.commit()
        log.info("news line diary=%s ok=%s topic=%s", diary_id, diary.news_line is not None, diary.news_topic)
