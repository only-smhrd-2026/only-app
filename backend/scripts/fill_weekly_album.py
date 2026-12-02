"""D129 전에 만든 주간 이야기에 사진첩 칸(사진별 주제)만 채운다 (12/2, 배포 뒤 한 번).

uv run python -m scripts.fill_weekly_album          # 채운 주 수를 출력
서버: docker compose exec -T api python -m scripts.fill_weekly_album
사진첩 대화가 있는 주만 AI 를 한 번씩 부른다. 이미 채운 주는 건너뛴다(여러 번 돌려도 같음).
"""

from sqlalchemy import select

from app.ai.weekly import fill_album
from app.db import SessionLocal
from app.models import WeeklySummary

with SessionLocal() as db:
    rows = db.execute(select(WeeklySummary.room_id, WeeklySummary.week_start).order_by(WeeklySummary.week_start)).all()
    called = sum(fill_album(db, room_id, week_start) for room_id, week_start in rows)
print(f"주 {len(rows)}개 중 AI 부른 주 {called}개")
