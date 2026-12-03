"""세션 API 계약 v1 (설계안 3절). 초석에서 고정 — 모양을 바꾸면 김승희(화면)를 리뷰어로."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

SessionKind = Literal["MEMORY", "ALBUM", "DIARY", "CHAT"]  # CHAT = 심심이 잡담 (D106)
SimFace = Literal["hello", "joy", "smile", "curious", "ask", "thumbs"]
ChatGo = Literal["DIARY", "ALBUM", "NEWS", "MIND"]
InputType = Literal["VOICE", "CHIP", "BUTTON", "TEXT"]  # TEXT = 대화의 '글로 쓰기' (D52 ⑤). 말과 같은 길로 저장
ChoiceMode = Literal["CHIPS", "TWO_BUTTONS"]
QuestionType = Literal["RECALL", "REMEMBER", "KNOWHOW", "THEN_NOW", "COMMON", "RECHECK", "CLOSING", "NONE"]
SessionState = Literal["CONTINUE", "ENDED"]
EndReason = Literal["COMPLETED", "USER_STOP", "NO_RESPONSE", "ERROR", "LIMIT"]


class AiOut(BaseModel):
    text: str
    audio_b64: str | None = None  # TTS mp3 base64. None 이면 브라우저 speechSynthesis (D5)
    suggestions: list[str] = Field(default_factory=list, max_length=4)  # 일기 기분 질문만 4개
    choice_mode: ChoiceMode = "CHIPS"
    question_type: QuestionType = "RECALL"
    # 11/23 힘든 말씀 뒤 위로 중인 턴 (D94 바꿈) — 대화는 이어지고, 화면은 전화 버튼 없이 심심이가 위로하는 얼굴
    care: bool = False
    # 잡담(CHAT, D106)만: 이 말에 어울리는 심심이 표정 · 어르신이 가자고 하신 화면(화면이 그 화면으로 데려간다)
    face: SimFace | None = None
    go: ChatGo | None = None


class SessionCreateIn(BaseModel):
    session_id: uuid.UUID  # 클라이언트가 생성 (재시도 멱등)
    kind: SessionKind
    photo_id: int | None = None
    pick_id: int | None = None
    activity_offer: int | None = None
    resume_of: uuid.UUID | None = None  # 잡담만: '지난 이야기'에서 [이어서 하기] 한 잡담 (D106)


class MoreIn(BaseModel):
    """POST /elder/sessions/{id}/more — 본문 없으면 [더 이야기하기], fix 면 [수정하기] (12/2, 오늘 대화만)."""

    fix: bool = False


class ChatItemOut(BaseModel):
    """'지난 이야기' 목록 한 줄 (D106). 대화 내용은 GET /elder/sessions/{id} 의 turns 로 읽는다."""

    session_id: uuid.UUID
    started_at: datetime
    title: str
    elder_turns: int  # 어르신이 말한 수


class SessionOut(BaseModel):
    session_id: uuid.UUID
    kind: SessionKind  # 회상 화면을 사진첩 대화에도 쓰므로 화면이 둘을 가른다
    photo_url: str | None  # /api/media/{key}. 사진 없는 대화(사진 안 고른 일기)는 None
    ai: AiOut
    state: SessionState
    end_reason: EndReason | None = None
    turn_no: int
    input_locked: bool = False
    urgent: Literal["BODY"] | None = None  # 몸이 위급하다는 말로 끝난 대화 — 화면이 [119 전화하기]를 띄운다 (11/19)


class TurnOut(BaseModel):
    """지난 말풍선 하나. 이어서 할 때 화면이 지난 말을 다시 보여 준다 (D52 ⑥). 저신뢰 확인 질문은 턴이 아니라 없다."""

    speaker: Literal["AI", "ELDER"]
    text: str


class SessionGetOut(BaseModel):
    session_id: uuid.UUID
    kind: SessionKind
    photo_url: str | None  # 새로고침 뒤에도 이 대화의 사진을 다시 보여 주게
    state: SessionState
    end_reason: EndReason | None = None
    last_ai: AiOut | None
    turn_no: int
    input_locked: bool
    turns: list[TurnOut] = Field(default_factory=list)  # 지금까지의 말 (오래된 것 → 마지막 질문)


class TurnIn(BaseModel):
    text: str | None = Field(default=None, max_length=500)
    input_type: InputType
    stt_confidence: float | None = Field(default=None, ge=0, le=1)
    retried: bool = False  # 다른 화면용: 확인 질문 뒤 같은 문장을 다시 보낼 때 true (이 앱은 "맞아요" 를 그대로 보냄)
    event: Literal["NO_RESPONSE"] | None = None


class SessionEndIn(BaseModel):
    reason: EndReason


class SessionEndOut(BaseModel):
    session_id: uuid.UUID
    state: SessionState
    end_reason: EndReason | None
    turn_no: int
