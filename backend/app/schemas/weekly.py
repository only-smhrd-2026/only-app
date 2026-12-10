"""주간 이야기 조회 계약. 빈 API의 응답 모양을 유지한다."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.config import WEEKLY_CHAT_ANSWER_MAX, WEEKLY_CHAT_HISTORY, WEEKLY_CHAT_MAX


class WeeklyChange(BaseModel):
    """'이번 주 달라진 점' 한 줄 — 문장은 서버가 만든다 (services/weekly.changes). 화면 쪽 짝은 api/types.ts."""

    kind: Literal["TALK_DAYS", "TALK_LENGTH", "MOOD", "RUDE", "CHECK", "CARE", "ALERT"]  # RUDE 거친 말 횟수 (D112)
    text: str
    tone: Literal["calm", "watch"]  # calm 평소 · watch 살펴볼 것


class WeeklyOut(BaseModel):
    week_start: date
    prev_week_start: date | None = None  # 지난 주 이야기가 있으면 그 주 월요일 — ‹ (WEEKLY_001)
    next_week_start: date | None = None  # 다음 주 이야기가 있으면 그 주 월요일 — ›
    memory_days: int
    diary_days: int
    qa_list: list[dict]
    recall_check: dict
    mood_trend: list[dict]
    talk_volume: dict
    diaries: list[dict]  # {diary_id, date, mood, illustration_url} — 그림 주소는 가족 홈 일기 카드와 같음, 없으면 None
    notes: dict | None
    changes: list[WeeklyChange]  # 지난 주들과 견준 변화·그 주 알림 이력. 자료가 모자란 줄은 없다 — 다 없으면 []
    # 주간 이야기 A안 (D123) — 신호·결론 한 줄·한 일·칸 5개. 모양은 services/weekly_report.build, 화면 짝은 api/types.ts
    report: dict
    # 12/10 맨 위 '답이 왔어요' 카드 — 이 가족이 아직 확인 안 한 여쭤보기 답 (가장 최근 주만, weekly_report.new_answers)
    new_answers: list[dict] = []


class AskIn(BaseModel):
    """심심이가 여쭤보기 (D123) — 그 주 report.asks 의 질문 그대로."""

    week_start: date
    question: str = Field(min_length=1, max_length=60)


class AskOut(BaseModel):
    question: str


class ChatLine(BaseModel):
    """묻기 창에 앞서 나눈 말 한 줄 — 서버는 대화를 저장하지 않아 화면이 들고 있다가 보낸다 (D134)."""

    who: Literal["가족", "심심이"]
    text: str = Field(max_length=WEEKLY_CHAT_ANSWER_MAX)


class ChatIn(BaseModel):
    """심심이에게 묻기 (D134) — 그 주 자료로 답한다."""

    week_start: date
    message: str = Field(min_length=1, max_length=WEEKLY_CHAT_MAX)
    history: list[ChatLine] = Field(default_factory=list, max_length=WEEKLY_CHAT_HISTORY)


class ChatAction(BaseModel):
    """답 아래 버튼 하나 — ASK 여쭤보기 맡기기 · PLAN 계획에 넣기 · UPLOAD 사진 올리기. note 는 코드가 쓴 고정 문장."""

    kind: Literal["ASK", "PLAN", "UPLOAD"]
    question: str | None = None
    topic: str | None = None
    note: str


class ChatOut(BaseModel):
    kind: Literal["ANSWER", "UNKNOWN", "REQUEST", "REFUSE"]
    text: str
    sources: list[str]  # 근거 — 표 줄 이름·화면 칸 이름
    action: ChatAction | None
    left: int  # 오늘 남은 횟수


class RequestIn(BaseModel):
    """계획에 넣기 (D134) — 바로 앞 답이 내놓은 사진 낱말 그대로."""

    topic: str = Field(min_length=1, max_length=10)
