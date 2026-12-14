"""일기 API 계약 (FR-DI-003~005, FR-FD-001, D36). 모양을 바꾸면 김승희(화면)를 리뷰어로."""

import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field, field_validator

from app.config import REPLY_MAX

Mood = Literal["GOOD", "SO_SO", "UPSET", "LONELY"]  # 좋았어요·그저 그랬어요·속상했어요·쓸쓸했어요 (D75)
IllustrationType = Literal["PHOTO", "AI_DRAWING", "NONE"]


class DraftOut(BaseModel):
    """일기 확인 화면(ELDER_DIARY_003)용 초안. 그림까지 기다린 뒤 돌려준다 (D36)."""

    session_id: uuid.UUID
    body: str
    mood: Mood
    photo_id: int | None  # [다시 말할래요] 때 같은 사진으로 새 대화를 열려고
    illustration_type: IllustrationType  # 사진 일기 PHOTO / 그림일기 AI_DRAWING / 그림 실패·사물 없음 NONE(글만)
    illustration_url: str | None  # PHOTO 면 /api/media/{key}
    illustration_b64: str | None  # AI_DRAWING 이면 그림 바이트 (게시 전이라 URL 없음)
    audio_b64: str | None = None  # 본문 + "이대로 올릴까요?" TTS. None 이면 브라우저 speechSynthesis (D5)


class ElderDiaryIn(BaseModel):
    """'네, 올려요'. 본문은 서버가 만든 초안을 그대로 쓴다 (어르신 일기는 수정 불가)."""

    request_id: uuid.UUID  # 멱등 키 (room_id, request_id)
    session_id: uuid.UUID


class DiaryCreateIn(BaseModel):
    request_id: uuid.UUID  # 멱등 키 (room_id, request_id)
    body: str = Field(max_length=2000)
    mood: Mood
    photo_id: int | None = None
    session_id: uuid.UUID | None = None
    illustration_type: IllustrationType = "NONE"


class ReactionIn(BaseModel):
    """가족이 어르신 일기에 보내는 이모지 (D54). on = '이 상태로 만들어 줘' — 같은 요청이 두 번 와도 결과가 같다."""

    kind: Literal["HEART", "SMILE", "CLAP"]
    on: bool


class ElderLikeIn(BaseModel):
    """어르신이 가족 일기에 누르는 [좋아요] (D54). 종류가 하나라 on 만."""

    on: bool


class ReplyIn(BaseModel):
    """가족이 어르신 일기에 남기는 한마디 (11/19). 한 줄로 만든 뒤(줄바꿈·제어 문자 → 빈칸, 앞뒤 빈칸 뗌) 1~40자."""

    text: str = Field(min_length=1, max_length=REPLY_MAX)

    @field_validator("text", mode="before")
    @classmethod
    def _one_line(cls, value):
        # 어르신께 한 문장으로 읽어 드리는 글. NUL 은 DB(JSONB)가 거부해 500 이 난다 — 여기서 빈칸으로
        return " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", value).split()) if isinstance(value, str) else value


class ReplyEditIn(ReplyIn):
    """내 글 한마디 고치기 (11/26) — at: 고칠 칸의 시각(응답의 at 그대로), text: 새 글(ReplyIn 과 같은 검사)."""

    at: str = Field(max_length=64)


class ReactionOut(BaseModel):
    by: Literal["ELDER", "FAMILY"]
    kind: Literal["LIKE", "HEART", "SMILE", "CLAP", "REPLY"]  # REPLY = 가족 한마디 (이모지와 따로 한 사람 1칸)
    user_id: int | None = None  # 가족만
    name: str | None = None  # 가족만 — 가족방 별명, 없으면 이름. 응답에만 있다 (DB 에는 user_id 만)
    # 가족 화면만 — 누른 가족의 프로필 사진 /api/media/… (11/27). 사진 없거나 방에서 나갔으면 키 없음
    profile_url: str | None = Field(default=None, exclude_if=lambda value: value is None)
    at: datetime
    # REPLY 칸의 글. 다른 칸은 응답에 text 키를 싣지 않는다 (DB 칸과 같이 — 값 없는 키는 안 넣음)
    text: str | None = Field(default=None, exclude_if=lambda value: value is None)
    # 목소리 답장 (D99) — 가족이 녹음한 소리 /api/media/… 와 길이(초). text 는 받아 적은 자막(빈 글일 수 있음)
    audio_url: str | None = Field(default=None, exclude_if=lambda value: value is None)
    audio_sec: int | None = Field(default=None, exclude_if=lambda value: value is None)


class DiaryOut(BaseModel):
    is_mine: bool = False
    diary_id: int
    room_id: int
    author_type: Literal["ELDER", "FAMILY"]
    author_name: str | None  # 어르신 일기면 "순자 할머니", 가족 일기면 가족 이름
    # 가족 일기를 쓴 사람이 가족방에 들어올 때 정한 별명(예: "큰딸"). 없거나 어르신 일기면 null.
    # 어르신 가족 소식 화면이 "큰딸 ○○" 처럼 관계와 이름을 같이 읽는다 (화면설계서 ELDER_FAMILY_001 ①)
    author_nickname: str | None = None
    # 가족 일기 쓴 사람의 프로필 사진 (11/27) — 가족 화면에만. 없거나 어르신 일기면 null(어르신은 방의 elder_photo_url)
    author_profile_url: str | None = None
    body: str
    mood: Mood
    illustration_type: IllustrationType
    illustration_url: str | None  # /api/media/{key} (사진 또는 그림일기 그림)
    posted_at: datetime
    read_by_elder: bool  # 어르신이 들었는지 (가족 일기용, FR-FD-004)
    read_by_me: bool  # 지금 보는 사람이 봤는지(내가 쓴 것은 true). 가족 홈 '새 일기 N개' 한 줄 (D36)
    # 리액션 (D54). 누른 사람마다 1칸 — 가족 HEART·SMILE·CLAP 은 어르신 일기에, 어르신 LIKE 는 가족 일기에.
    # 가족 한마디 REPLY 는 이모지와 따로 한 사람 1칸(어르신 일기에), 이모지 칸들 뒤에 온다. name 은 응답에만 있다
    reactions: list[ReactionOut]


class DiaryListOut(BaseModel):
    diaries: list[DiaryOut]
    has_more: bool = False


class HeartOut(BaseModel):
    """어르신이 아직 못 들은 가족 이모지·한마디 한 개 — 가족 소식 첫 장 '하트가 왔어요' (D63, 한마디는 11/19)."""

    diary_id: int  # 어르신이 쓴 어느 일기에 보냈는지
    kind: Literal["HEART", "SMILE", "CLAP", "REPLY"]
    name: str | None  # 보낸 가족의 가족방 별명, 없으면 이름
    at: datetime
    # REPLY 의 글 — 화면이 "큰딸이 ‘…’래요."로 읽는다. 이모지 칸은 text 키를 싣지 않는다
    text: str | None = Field(default=None, exclude_if=lambda value: value is None)
    # 목소리 답장 (D99) — 화면이 한 장씩 보여 주고 가족 목소리를 틀어 드린다. text 는 자막
    audio_url: str | None = Field(default=None, exclude_if=lambda value: value is None)
    audio_sec: int | None = Field(default=None, exclude_if=lambda value: value is None)
    # 11/23 어느 일기에 왔는지 — 그 일기 글(11/24 전체, 화면이 두 줄로 줄임)·올린 시각·사진(그림) 작은 그림. 없으면 null
    diary_body: str
    diary_posted_at: datetime
    diary_thumb_url: str | None = None


class FamilyNewsOut(DiaryListOut):
    """어르신 가족 소식 (GET /elder/family-news): 안 들은 가족 일기 + 아직 못 들은 가족 이모지·한마디(받은 순서)."""

    hearts: list[HeartOut]


class HeartsHeardIn(BaseModel):
    # 읽어 드린 마지막 하트·한마디의 at. 그 뒤에 온 것은 다음에 읽어 드린다. 시간대 없는 시각은 422
    until: AwareDatetime


class MemoryCardOut(BaseModel):
    """가족 홈 회상 카드 (D115, 11/27) — 회상 대화의 사진·가족용 요약·좋아요(HEART)·댓글(REPLY)."""

    session_id: uuid.UUID
    room_id: int
    photo_url: str | None
    summary: str
    ended_at: datetime  # 끝난 시각, 끝난 표시 없이 둔 대화면 시작 시각 — 피드에서 일기와 이 시각으로 섞인다
    reactions: list[ReactionOut]
    fixed: bool = False  # 어르신이 [수정하기]로 고치신 대화 — 카드에 '고친 이야기' (12/2)


class MemoryListOut(BaseModel):
    memories: list[MemoryCardOut]


class MemoryReactionIn(BaseModel):
    """회상 카드 좋아요 — 하트 하나뿐(인스타식, 11/27). on = '이 상태로 만들어 줘'."""

    kind: Literal["HEART"]
    on: bool
