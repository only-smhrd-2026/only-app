"""달력 응답 모양 (11/25 사용자 — 인스타 스토리 보관함처럼).

화면 쪽 짝은 frontend/src/api/types.ts — 바꾸면 김승희를 리뷰어로. 달은 'YYYY-MM' 글자, 날은 한국 날짜.
"""

import datetime as dt
import uuid

from pydantic import BaseModel

from app.schemas.diaries import DiaryOut


class CalendarDay(BaseModel):
    date: dt.date
    count: int  # 그날 일기 수
    thumb_url: str | None  # 그날 첫 사진(그림) 일기의 그림 — 사진 있는 일기가 없으면 null(화면이 심심이)


class CalendarOut(BaseModel):
    """가족 일기 달력 한 달 (GET /rooms/{id}/calendar) — 어르신 일기·가족 오늘 소식 모두."""

    month: str
    days: list[CalendarDay]  # 일기가 있는 날만, 이른 날 먼저
    prev_month: str | None  # 일기가 있는 바로 앞 달·뒤 달 — 없으면 null
    next_month: str | None


class CalendarDayOut(BaseModel):
    """그날 일기 (GET /rooms/{id}/calendar/{date})."""

    date: dt.date
    diaries: list[DiaryOut]  # 올린 시각 순서(아침 → 저녁)
    prev_date: dt.date | None  # 일기가 있는 전날·다음 날 — 없으면 null
    next_date: dt.date | None


class PastNewsOut(BaseModel):
    """어르신 '지난 가족 소식' 한 주 (GET /elder/family-news/past?week=) — 이미 들은 가족 일기. 12/2 달 → 주(월~일)."""

    week: dt.date  # 그 주 월요일
    diaries: list[DiaryOut]  # 올린 시각 순서
    prev_week: dt.date | None  # 들은 가족 일기가 있는 바로 앞 주·뒤 주의 월요일
    next_week: dt.date | None


class RecallOut(BaseModel):
    """지난 회상 하루 — 그날 오늘의 한 장 대화 (12/2)."""

    session_id: uuid.UUID
    date: dt.date  # 대화를 시작한 한국 날짜
    photo_url: str
    # 회상 카드 요약. null = 아직 만드는 중, '' = 가족에게 안 보이는 대화(비밀 부탁) — 둘 다 화면이 고정 문장
    summary: str | None
    can_fix: bool  # 오늘 대화만 [수정하기]


class RecallWeekOut(BaseModel):
    """어르신 '지난 회상' 한 주 (GET /elder/recalls?week=) — 월~일, 날마다 오늘의 한 장 대화 하나."""

    week: dt.date
    recalls: list[RecallOut]  # 이른 날 먼저
    prev_week: dt.date | None  # 회상이 있는 바로 앞 주 월요일
    next_week: dt.date | None  # 뒤 주 — 이번 주에서는 늘 null
