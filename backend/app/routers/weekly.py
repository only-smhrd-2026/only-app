"""가족방 주간 이야기 조회. AI 요약·게시 전 집계도 조회한다.

POST /asks — 심심이가 여쭤보기 (D123): 그 주 '이렇게 여쭤보세요' 질문 하나를 골라 다음 회상·잡담 첫 질문으로 맡긴다.
"""

from datetime import date

from fastapi import APIRouter
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.deps import DB, CurrentUser, require_member
from app.errors import ApiError
from app.models import Diary, FamilyAsk, FamilyRoom, WeeklySummary
from app.routers.diaries import _rows as diary_rows
from app.schemas.weekly import AskIn, AskOut, WeeklyOut
from app.services import weekly_report
from app.services.weekly import changes

router = APIRouter(prefix="/rooms/{room_id}/weekly", tags=["weekly"])


@router.get("", response_model=WeeklyOut)
def get_weekly(room_id: int, user: CurrentUser, db: DB, week_start: date | None = None):
    require_member(room_id, user, db)
    stmt = select(WeeklySummary).where(WeeklySummary.room_id == room_id)
    if week_start is not None:
        stmt = stmt.where(WeeklySummary.week_start == week_start)
    row = db.scalar(stmt.order_by(WeeklySummary.week_start.desc()).limit(1))
    if row is None:
        raise ApiError(404, "WEEKLY_NOT_FOUND", "아직 주간 이야기가 없어요")
    # 일기 사진 줄(WEEKLY_001, 목업 ⑤): 가족 홈 일기 카드와 같은 그림 주소. 지워진 일기는 None
    ids = [d["diary_id"] for d in row.diaries]
    shown = diary_rows(db, db.get(FamilyRoom, room_id), Diary.diary_id.in_(ids), me=user.user_id)
    urls = {d.diary_id: d.illustration_url for d in shown}
    # ‹ › 지난 주·다음 주 — 그 주 줄이 있을 때만
    week, mine = WeeklySummary.week_start, WeeklySummary.room_id == room_id
    next_week = db.scalar(select(func.min(week)).where(mine, week > row.week_start))
    return WeeklyOut(
        prev_week_start=db.scalar(select(func.max(week)).where(mine, week < row.week_start)),
        next_week_start=next_week,
        week_start=row.week_start,
        memory_days=row.memory_days,
        diary_days=row.diary_days,
        qa_list=row.qa_list,
        recall_check=row.recall_check,
        mood_trend=row.mood_trend,
        talk_volume=row.talk_volume,
        diaries=[{**d, "illustration_url": urls.get(d["diary_id"])} for d in row.diaries],
        notes=row.notes,
        changes=changes(db, row),
        report=weekly_report.build(db, row, latest=next_week is None),
    )


@router.post("/asks", response_model=AskOut, status_code=201)
def ask(room_id: int, body: AskIn, user: CurrentUser, db: DB):
    """[심심이가 여쭤보기] (D123) — 그 주 report.asks 중 하나만 받는다(가족이 쓴 글은 받지 않음).

    방마다 기다리는 질문 1개 (uq_family_asks_room_waiting)."""
    require_member(room_id, user, db)
    row = db.scalar(
        select(WeeklySummary).where(WeeklySummary.room_id == room_id, WeeklySummary.week_start == body.week_start)
    )
    if row is None or body.question not in (row.report or {}).get("asks", []):
        raise ApiError(404, "ASK_NOT_FOUND", "이 질문은 여쭤볼 수 없어요")
    made = db.execute(
        pg_insert(FamilyAsk)
        .values(room_id=room_id, user_id=user.user_id, question=body.question)
        .on_conflict_do_nothing(index_elements=["room_id"], index_where=FamilyAsk.session_id.is_(None))
        .returning(FamilyAsk.ask_id)
    ).scalar_one_or_none()
    db.commit()
    if made is None:
        raise ApiError(409, "ASK_WAITING", "이미 여쭤볼 질문이 있어요. 여쭌 뒤에 또 부탁해 주세요")
    return AskOut(question=body.question)
