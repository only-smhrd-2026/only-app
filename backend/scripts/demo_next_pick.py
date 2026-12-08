"""시연 방의 오늘 사진을 새 사진으로 바꾼다 (12/16 발표 시연) — 설정 화면 [오늘 사진 다시]와 같은 일을 터미널에서.

python -m scripts.demo_next_pick --room-id 14 [--photo-id N] --force

할머니 폰은 홈으로 돌아오면(다른 화면에서 홈으로) 새 사진이 뜬다. 하는 일은 picks.demo_next.
"""

import argparse

from sqlalchemy.engine import make_url

from app.config import settings, today_kst
from app.db import SessionLocal
from app.models import Photo
from app.services import picks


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
        if args.photo_id is not None:
            photo = db.get(Photo, args.photo_id)
            if photo is None or photo.room_id != args.room_id:
                raise SystemExit(f"방 {args.room_id} 에 사진 {args.photo_id} 이 없어요")
        pick = picks.demo_next(db, args.room_id, today_kst(), args.photo_id)
        print("새 오늘 사진:", pick.photo_id if pick else "없음(쓸 수 있는 사진이 없어요)")


if __name__ == "__main__":
    main()
