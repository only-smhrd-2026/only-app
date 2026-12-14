"""오늘의 한 장 선정 (FR-ME-004, FR-ME-005, D44).

가족방의 사용 가능한 FAMILY 사진 중 오늘 업로드와 최근 14일 내 대화 완료 사진을 제외하고 1장.
무작위지만 어르신 반응으로 무게를 둔다(_pool, 11/19): 슬퍼하신 사진은 쉬고, 길게 이야기하신 주제는 더, 넘기신 주제는 덜.
후보가 0장이면(사진이 적은 방이 14일 안에 다 이야기함) 가장 오래전에 이야기한 사진을 다시 고른다.
INSERT … ON CONFLICT (room_id, pick_date) DO NOTHING 이라 잡과 지연 보정(D9)이 동시에 돌아도 하루 1장.
"""

from __future__ import annotations

import random
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from statistics import mean

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.ai.quiz import photo_tags
from app.config import PICK_LEARN_DAYS, PICK_LIKE, TZ
from app.models import ELDER_SPOKE, DailyPick, Photo, TalkSession, WeeklySummary


def today_pick(db: Session, room_id: int, today: date) -> DailyPick | None:
    return db.scalar(select(DailyPick).where(DailyPick.room_id == room_id, DailyPick.pick_date == today))


def learn(db: Session, room_id: int, today: date) -> tuple[dict[int, str | None], set[int], set[str]]:
    """어르신 반응 (11/19 돌봄 루프) — (사진별 이름표, 쉬게 할 사진, 좋아하시는 주제). 오늘까지 PICK_LEARN_DAYS 일.

    _pool 과 주간 이야기 '심심이가 할 일'(D133)이 같은 규칙을 쓴다.
    - 그 사진으로 이야기하다 많이 슬퍼하시거나 위급 신호가 났으면 쉬게 할 사진
    - 주제 하나의 대화가 두 번은 쌓였고 평균보다 PICK_LIKE 배 길면 좋아하시는 주제 (한 번의 긴 대화로 쏠리지 않게)
    """
    since = today - timedelta(days=PICK_LEARN_DAYS)
    photos = db.scalars(select(Photo).where(Photo.room_id == room_id, Photo.status == "ACTIVE"))
    tags = {p.photo_id: next((tag for tag in photo_tags(p) if tag), None) for p in photos}
    talks = db.execute(
        select(TalkSession.photo_id, TalkSession.emotion_flag, TalkSession.turns).where(
            TalkSession.room_id == room_id,
            TalkSession.kind == "MEMORY",
            TalkSession.photo_id.is_not(None),
            TalkSession.started_at >= datetime.combine(since, time.min, tzinfo=TZ),
            TalkSession.started_at < datetime.combine(today + timedelta(days=1), time.min, tzinfo=TZ),
            ELDER_SPOKE,
        )
    ).all()
    rest = {
        photo_id
        for photo_id, flag, turns in talks
        if flag == "RISK" or any(turn.get("signal") == "SAD" for turn in turns)
    }
    words: dict[str, list[int]] = defaultdict(list)
    for photo_id, _, turns in talks:
        if tags.get(photo_id):
            said = [str(turn.get("text", "")) for turn in turns if turn.get("speaker") == "ELDER"]
            words[tags[photo_id]].append(sum(len(text.split()) for text in said))
    every = [n for counts in words.values() for n in counts]
    liked = {tag for tag, counts in words.items() if len(counts) >= 2 and mean(counts) > mean(every) * PICK_LIKE}
    return tags, rest, liked


def match_photos(db: Session, room_id: int, topic: str) -> set[int]:
    """'계획에 넣기' 낱말(D134)에 맞는 사진 — 활동·주제 이름이 같거나 사진 설명(caption·people_note)에 낱말이 있으면."""
    photos = db.scalars(select(Photo).where(Photo.room_id == room_id, Photo.status == "ACTIVE"))
    return {p.photo_id for p in photos if topic in photo_tags(p) or topic in f"{p.caption or ''} {p.people_note or ''}"}


def requested(db: Session, room_id: int) -> set[int]:
    """가족이 '계획에 넣기'로 부탁한 주제의 사진 (D134) — 가장 최근 주간 이야기에 저장된 것만, 다음 주간 이야기까지."""
    report = db.scalar(
        select(WeeklySummary.report)
        .where(WeeklySummary.room_id == room_id)
        .order_by(WeeklySummary.week_start.desc())
        .limit(1)
    )
    return {p for r in (report or {}).get("requests", []) for p in match_photos(db, room_id, r["topic"])}


def _pool(db: Session, room_id: int, candidates: list[int], today: date) -> list[int]:
    """후보를 뽑힐 무게만큼 되풀이한 목록 (11/19 돌봄 루프 — 어르신 반응을 다음 사진 고르기에).

    - 쉬게 할 사진(learn)은 뺀다
    - 좋아하시는 주제(learn)·가족이 부탁한 주제(requested, D134) 사진은 4칸, 두 번 넘게 넘기신 주제는 1칸, 나머지 2칸
    쉬게 할 사진을 빼고 남는 것이 없으면 후보 그대로(비우지 않는다). 새 주제도 늘 2칸은 있어 계속 섞여 나온다.
    """
    since = today - timedelta(days=PICK_LEARN_DAYS)
    tags, rest, liked = learn(db, room_id, today)
    skips = Counter(
        tags.get(photo_id)
        for photo_id in db.scalars(
            select(DailyPick.photo_id).where(
                DailyPick.room_id == room_id, DailyPick.status == "SKIPPED", DailyPick.pick_date >= since
            )
        )
    )

    asked = requested(db, room_id)

    def weight(photo_id: int) -> int:
        tag = tags.get(photo_id)
        return 4 if tag in liked or photo_id in asked else 1 if tag and skips[tag] >= 2 else 2

    return [p for p in candidates if p not in rest for _ in range(weight(p))] or list(candidates)


def never_picked(db: Session, room_id: int) -> bool:
    """오늘의 한 장이 한 번도 없던 가족방 — 연결 첫날 (11/30 점검 ②)."""
    return db.scalar(select(DailyPick.pick_id).where(DailyPick.room_id == room_id).limit(1)) is None


def select_pick(db: Session, room_id: int, today: date) -> DailyPick | None:
    # 평소엔 어제까지 올린 사진만 — 첫날은 오늘 올린 사진도 바로 (연결한 날 [오늘 사진]이 비지 않게, 11/30 점검 ②)
    since = None if never_picked(db, room_id) else datetime.combine(today, time.min, tzinfo=TZ)
    usable = (
        Photo.room_id == room_id,
        Photo.status == "ACTIVE",
        Photo.source == "FAMILY",
        Photo.usable.is_not(False),
        *([Photo.uploaded_at < since] if since else []),
    )
    recent = select(DailyPick.photo_id).where(
        DailyPick.room_id == room_id,
        DailyPick.pick_date >= today - timedelta(days=14),
        DailyPick.status == "COMPLETED",
    )
    candidates = db.scalars(select(Photo.photo_id).where(*usable, Photo.photo_id.not_in(recent))).all()
    if candidates:
        photo_id = random.choice(_pool(db, room_id, candidates, today))
    else:
        # 14일 안에 다 이야기한 방(사진이 적은 방)도 비우지 않는다: 가장 오래전에 이야기한 사진부터 다시 (D44)
        last_done = (
            select(DailyPick.photo_id, func.max(DailyPick.pick_date).label("done"))
            .where(DailyPick.room_id == room_id, DailyPick.status == "COMPLETED")
            .group_by(DailyPick.photo_id)
            .subquery()
        )
        photo_id = db.scalar(
            select(Photo.photo_id)
            .outerjoin(last_done, last_done.c.photo_id == Photo.photo_id)
            .where(*usable)
            .order_by(last_done.c.done.asc().nulls_first(), Photo.photo_id)
            .limit(1)
        )
        if photo_id is None:  # 쓸 수 있는 사진 자체가 없음(오늘 올린 사진뿐이거나 usable=false 뿐)
            return None
    stmt = (
        pg_insert(DailyPick)
        .values(room_id=room_id, pick_date=today, photo_id=photo_id, status="PENDING")
        .on_conflict_do_nothing(constraint="uq_daily_picks_room_id_pick_date")
    )
    db.execute(stmt)
    db.commit()
    return today_pick(db, room_id, today)


def demo_next(db: Session, room_id: int, today: date, photo_id: int | None = None) -> DailyPick | None:
    """시연 방 오늘 사진을 새로 고른다 (12/16 발표 시연, 12/8 사용자) — 오늘 사진 대화를 처음부터 다시 보여 주기.

    오늘 사진 기록만 지우고 select_pick 으로 다시 고른다. 오늘 이야기한 사진은 뺀다. photo_id 를 주면 그 사진으로.
    나눈 대화는 남는다(지난 회상은 대화로 찾는다) — 대화의 pick_id 만 비운다.
    """
    old = today_pick(db, room_id, today)
    if old:
        db.execute(update(TalkSession).where(TalkSession.pick_id == old.pick_id).values(pick_id=None))
        db.delete(old)
        db.flush()
    if photo_id is not None:
        db.add(DailyPick(room_id=room_id, pick_date=today, photo_id=photo_id, status="PENDING"))
        db.commit()
        return today_pick(db, room_id, today)
    talked = set(
        db.scalars(
            select(TalkSession.photo_id).where(
                TalkSession.room_id == room_id,
                TalkSession.kind == "MEMORY",
                TalkSession.started_at >= datetime.combine(today, time.min, tzinfo=TZ),
            )
        )
    )
    # ponytail: 무작위 고르기를 다시 돌림 — 오늘 이야기 안 한 사진이 남아 있으면 거의 늘 거기서 나온다
    for _ in range(20):
        pick = select_pick(db, room_id, today)  # 안에서 commit
        if pick is None or pick.photo_id not in talked:
            return pick
        db.execute(delete(DailyPick).where(DailyPick.pick_id == pick.pick_id))
    return select_pick(db, room_id, today)  # 오늘 이야기한 사진뿐이면 그중에서
