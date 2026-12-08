"""시연 방의 오늘 사진을 새 사진으로 바꾼다 (12/16 발표 시연 — 오늘 사진 대화를 처음부터 다시 보여 주기).

python -m scripts.demo_next_pick --room-id 14 [--photo-id N] --force

오늘 사진 기록(daily_picks)만 지우고 평소 고르기(picks.select_pick)로 새로 한 장 고른다.
그 사진으로 나눈 대화는 남는다 — 지난 회상은 대화로 찾고, 대화의 pick_id 만 비운다.
오늘 이미 이야기한 사진은 빼고 고른다. --photo-id 를 주면 그 사진으로.
할머니 폰은 홈으로 돌아오면(다른 화면에서 홈으로) 새 사진이 뜬다.
"""

import argparse
from datetime import datetime, time

from sqlalchemy import delete, select, update
from sqlalchemy.engine import make_url

from app.config import TZ, settings, today_kst
from app.db import SessionLocal
from app.models import DailyPick, Photo, TalkSession
from app.services import picks


def next_pick(db, room_id: int, photo_id: int | None = None) -> DailyPick | None:
    today = today_kst()
    old = picks.today_pick(db, room_id, today)
    if old:
        db.execute(update(TalkSession).where(TalkSession.pick_id == old.pick_id).values(pick_id=None))
        db.delete(old)
        db.flush()
    if photo_id is not None:
        photo = db.get(Photo, photo_id)
        if photo is None or photo.room_id != room_id:
            raise SystemExit(f"방 {room_id} 에 사진 {photo_id} 이 없어요")
        db.add(DailyPick(room_id=room_id, pick_date=today, photo_id=photo_id, status="PENDING"))
        db.commit()
        return picks.today_pick(db, room_id, today)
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
        pick = picks.select_pick(db, room_id, today)  # 안에서 commit
        if pick is None or pick.photo_id not in talked:
            return pick
        db.execute(delete(DailyPick).where(DailyPick.pick_id == pick.pick_id))
    return picks.select_pick(db, room_id, today)  # 오늘 이야기한 사진뿐이면 그중에서


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--room-id", type=int, required=True)
    parser.add_argument("--photo-id", type=int)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    local = make_url(settings.DATABASE_URL).host in ("localhost", "127.0.0.1", "::1")
    if (not settings.is_dev or not local) and not args.force:
        parser.exit(1, "운영 DB 에는 --force 를 붙여야 바꿀 수 있어요\n")
    with SessionLocal() as db:
        pick = next_pick(db, args.room_id, args.photo_id)
        db.commit()
        print("새 오늘 사진:", pick.photo_id if pick else "없음(쓸 수 있는 사진이 없어요)")


if __name__ == "__main__":
    main()
