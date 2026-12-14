"""위급 알림(가족 홈 긴급 카드) 계약. 화면 쪽 짝은 frontend/src/api/types.ts — 바꾸면 김승희를 리뷰어로."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class AlertOut(BaseModel):
    alert_id: int
    kind: Literal["MOOD", "BODY"]  # MOOD 마음 위급(D55), BODY 몸 위급 — 카드의 안내 문장이 다르다
    created_at: datetime
    acked_at: datetime | None  # None = 아직 아무도 [제가 연락했어요]를 누르지 않음
    acked_by_name: str | None
    acked_by_me: bool
    missed_at: datetime | None = None  # 11/23 가족이 전화했는데 '안 받으세요'를 누른 시각 (마지막으로 누른 것)
    missed_by_name: str | None = None
    from_check: bool = False  # 12/3 마음 체크 9번에서 온 알림 — 카드 문장이 다르다(무엇을 답하셨는지는 없음)
    talk_too: bool = False  # 12/9 마음 체크 알림 뒤 대화에서도 위급한 말씀 — 카드에 한 줄 더 (무슨 말인지는 없음)
