"""가족방 주간 이야기 조회. AI 요약·게시 전 집계도 조회한다.

POST /asks — 심심이가 여쭤보기 (D123): 그 주 '이렇게 여쭤보세요' 질문 하나를 골라 다음 회상·잡담 첫 질문으로 맡긴다.
POST /chat · /requests — 심심이에게 묻기·계획에 넣기 (D134, services/weekly_chat).
"""

from datetime import date

from fastapi import APIRouter
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.config import WEEKLY_CHAT_PER_DAY, WEEKLY_REQ_MAX, room_cap
from app.deps import DB, CurrentUser, require_member
from app.errors import ApiError
from app.models import Diary, FamilyAsk, FamilyRoom, WeeklySummary
from app.routers.diaries import _rows as diary_rows
from app.schemas.weekly import AskIn, AskOut, ChatIn, ChatOut, RequestIn, WeeklyOut
from app.security import daily_allowed, daily_left
from app.services import weekly_chat, weekly_report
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
        new_answers=weekly_report.new_answers(db, room_id, user.user_id, row.week_start) if next_week is None else [],
    )


@router.post("/asks", response_model=AskOut, status_code=201)
def ask(room_id: int, body: AskIn, user: CurrentUser, db: DB):
    """[심심이가 여쭤보기] (D123) — 그 주 report.asks 중 하나만 받는다(가족이 쓴 글은 받지 않음).

    방마다 기다리는 질문 1개 (uq_family_asks_room_waiting)."""
    require_member(room_id, user, db)
    row = db.scalar(
        select(WeeklySummary).where(WeeklySummary.room_id == room_id, WeeklySummary.week_start == body.week_start)
    )
    # 그 주 질문이거나, 이 사람이 바로 앞에 심심이에게 물어 받은 질문 (D134 — AI 가 다듬고 코드가 검사한 것)
    drafted = weekly_chat.drafts.get((room_id, user.user_id), {}).get("ask")
    if row is None or (body.question not in (row.report or {}).get("asks", []) and body.question != drafted):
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


@router.post("/chat", response_model=ChatOut)
def chat(room_id: int, body: ChatIn, user: CurrentUser, db: DB):
    """심심이에게 묻기 (D134) — 그 주 자료로 답한다. 대화는 저장하지 않고, 한 사람 하루 WEEKLY_CHAT_PER_DAY 번."""
    out = get_weekly(room_id, user, db, body.week_start)  # 멤버 확인·그 주 없으면 404 도 여기서
    kind = f"weekly_chat:{user.user_id}"
    cap = room_cap(room_id, WEEKLY_CHAT_PER_DAY)
    if not daily_allowed(kind, cap):
        raise ApiError(429, "CHAT_LIMIT", "오늘은 다 물으셨어요. 내일 다시 물어 주세요")
    hon = db.get(FamilyRoom, room_id).elder_honorific
    history = [line.model_dump() for line in body.history]
    got = weekly_chat.answer(db, room_id, user.user_id, out, hon, body.message.strip(), history)
    # 시연 방은 상한이 커도 화면에는 평소 상한 안의 숫자로 ('오늘 990번 남았어요' 대신, 12/10)
    return ChatOut(**got, left=min(daily_left(kind, cap), WEEKLY_CHAT_PER_DAY))


@router.post("/requests", response_model=RequestIn, status_code=201)
def add_request(room_id: int, body: RequestIn, user: CurrentUser, db: DB):
    """계획에 넣기 (D134) — 바로 앞 답이 내놓은 사진 낱말을 가장 최근 주간 이야기에 저장한다(새 표 없음, report JSONB).

    다음 주간 이야기까지 오늘의 한 장이 그 사진을 더 자주 고른다(picks.requested). 같은 낱말은 가족 이름만 더한다."""
    require_member(room_id, user, db)
    if weekly_chat.drafts.get((room_id, user.user_id), {}).get("topic") != body.topic:
        raise ApiError(404, "REQUEST_NOT_FOUND", "이 부탁은 넣을 수 없어요. 심심이에게 다시 말해 주세요")
    row = db.scalar(
        select(WeeklySummary)
        .where(WeeklySummary.room_id == room_id)
        .order_by(WeeklySummary.week_start.desc())
        .limit(1)
        .with_for_update()  # 두 가족이 동시에 넣어도 한쪽이 지워지지 않게
    )
    if row is None:
        raise ApiError(404, "WEEKLY_NOT_FOUND", "아직 주간 이야기가 없어요")
    report = row.report or {}
    reqs = [dict(r) for r in report.get("requests", [])]
    same = next((r for r in reqs if r["topic"] == body.topic), None)
    if same:
        if user.user_id not in same["user_ids"]:
            same["user_ids"] = [*same["user_ids"], user.user_id]
    elif len(reqs) >= WEEKLY_REQ_MAX:
        raise ApiError(409, "REQUEST_FULL", "이번 주 부탁이 가득 찼어요. 다음 주간 이야기에서 다시 부탁해 주세요")
    else:
        reqs.append({"topic": body.topic, "user_ids": [user.user_id]})
    row.report = {**report, "requests": reqs}  # 새 dict 를 넣어야 JSONB 가 저장된다
    db.commit()
    weekly_chat.drafts.get((room_id, user.user_id), {}).pop("topic", None)
    return body
