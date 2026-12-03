"""기존 기록을 보존하며 시연용 지난 기록을 넣는다. backend에서 python -m scripts.demo_data --room-id 1."""

import argparse
import uuid
from datetime import datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.ai.weekly import summarize
from app.config import STORY_KEEP_DAYS, TZ, now_kst, settings
from app.db import SessionLocal
from app.models import Diary, FamilyRoom, MoodCheck, Notification, StoryFact, TalkSession, WeeklySummary
from app.routers.devices import notify_family
from app.routers.mood import check_level, score
from app.services import care, weekly


def fill(db: Session, room_id: int, now: datetime) -> dict[str, int]:
    """같은 방·날짜에는 같은 번호를 사용한다. 기존 줄은 변경하지 않는다."""
    room = db.get(FamilyRoom, room_id, with_for_update=True)
    if room is None or room.status != "ACTIVE":
        raise ValueError("가족방이 없거나 닫혀 있어 시연 자료를 넣지 않았어요")
    now = now.astimezone(TZ)
    counts = {"sessions": 0, "diaries": 0, "mood_checks": 0, "weekly_summaries": 0, "hearts": 0, "notifications": 0}
    counts["story_facts"] = 0

    def key(kind, day):
        return uuid.uuid5(uuid.NAMESPACE_URL, f"haru-demo:{room_id}:{kind}:{day.isoformat()}")

    for offset in range(1, 6):
        at = (now - timedelta(days=offset)).replace(hour=10, minute=0, second=0, microsecond=0)
        turns = [
            {
                "turn_no": 1,
                "speaker": "AI",
                "text": "사진을 보니 어떤 기억이 떠오르세요?",
                "created_at": at.isoformat(),
            },
            {
                "turn_no": 2,
                "speaker": "ELDER",
                "text": "마당에서 가족과 꽃을 가꾸던 기억이 나요",
                "created_at": (at + timedelta(seconds=10)).isoformat(),
                "reply_to_turn_no": 1,
            },
        ]
        counts["sessions"] += (
            db.execute(
                pg_insert(TalkSession)
                .values(
                    session_id=key("talk", at.date()),
                    room_id=room_id,
                    kind="MEMORY",
                    input_mode="VOICE",
                    started_at=at,
                    ended_at=at + timedelta(minutes=2),
                    end_reason="COMPLETED",
                    turn_count=2,
                    duration_sec=120,
                    emotion_flag="LOW" if offset == 3 else "NONE",
                    turns=turns,
                )
                .on_conflict_do_nothing()
                .returning(TalkSession.session_id)
            ).scalar_one_or_none()
            is not None
        )
    yesterday = (now - timedelta(days=1)).date()
    session_id = key("talk", yesterday)
    exists = db.scalar(
        select(StoryFact.fact_id)
        .where(StoryFact.room_id == room_id, StoryFact.session_id == session_id, StoryFact.source_turn_no == 2)
        .limit(1)
    )
    if exists is None:
        db.add(
            StoryFact(
                room_id=room_id,
                session_id=session_id,
                source_turn_no=2,
                fact_text="마당에서 가족과 꽃을 가꾸셨다고 해요",
                kind="EVENT",
                fact_date=yesterday,
                expires_at=datetime.combine(yesterday + timedelta(days=STORY_KEEP_DAYS), time(0), tzinfo=TZ),
            )
        )
        counts["story_facts"] = 1
    for offset, mood in enumerate(("GOOD", "SO_SO", "UPSET", "LONELY"), 1):
        at = (now - timedelta(days=offset)).replace(hour=18, minute=0, second=0, microsecond=0)
        inserted = (
            db.execute(
                pg_insert(Diary)
                .values(
                    room_id=room_id,
                    author_type="ELDER",
                    body="오늘은 동네를 천천히 산책했어요.",
                    mood=mood,
                    illustration_type="NONE",
                    request_id=key("diary", at.date()),
                    posted_at=at,
                    reactions=[{"by": "FAMILY", "user_id": room.owner_user_id, "kind": "HEART", "at": now.isoformat()}]
                    if offset == 1
                    else [],
                )
                .on_conflict_do_nothing()
                .returning(Diary.diary_id)
            ).scalar_one_or_none()
            is not None
        )
        counts["diaries"] += inserted
        counts["hearts"] += int(inserted and offset == 1)
    for offset in (1, 2):
        at = (now - timedelta(days=offset)).replace(hour=17, minute=0, second=0, microsecond=0)
        counts["diaries"] += (
            db.execute(
                pg_insert(Diary)
                .values(
                    room_id=room_id,
                    author_type="FAMILY",
                    author_user_id=room.owner_user_id,
                    body="오늘도 잘 지내고 있어요. 함께 산책할 날을 기다려요.",
                    mood="GOOD",
                    illustration_type="NONE",
                    request_id=key("family-diary", at.date()),
                    posted_at=at,
                )
                .on_conflict_do_nothing()
                .returning(Diary.diary_id)
            ).scalar_one_or_none()
            is not None
        )
    for kind, title, link in (
        ("DIARY_POSTED", "시연 일기 소식 1", "HOME_001"),
        ("DIARY_POSTED", "시연 일기 소식 2", "HOME_001"),
        ("DEVICE_CONNECTED", "시연 기기가 연결되었어요", "GROUP_002"),
    ):
        exists = db.scalar(
            select(Notification.notification_id)
            .where(
                Notification.room_id == room_id,
                Notification.kind == kind,
                Notification.title == title,
                Notification.link_screen == link,
            )
            .limit(1)
        )
        if exists is None:
            notify_family(db, room_id, kind, title, link=link)
            new = [n for n in db.new if isinstance(n, Notification)]
            for notification in new:
                notification.sent_at = now
            counts["notifications"] += len(new)
    day = (now - timedelta(days=10)).date()
    counts["mood_checks"] += (
        db.execute(
            pg_insert(MoodCheck)
            .values(
                room_id=room_id,
                check_date=day,
                answers=[0] * 8,
                total=0,
                level="USUAL",
                created_at=now - timedelta(days=10),
            )
            .on_conflict_do_nothing()
            .returning(MoodCheck.check_id)
        ).scalar_one_or_none()
        is not None
    )
    db.commit()
    week = weekly.window(now)[2]
    before = db.scalar(
        select(WeeklySummary.summary_id).where(
            WeeklySummary.room_id == room_id,
            WeeklySummary.week_start == week,
        )
    )
    weekly.build(db, room_id, now)
    counts["weekly_summaries"] = int(before is None)
    summarize(db, room_id, week)
    return counts


def completed_weeks(now: datetime) -> list[datetime]:
    end = weekly.window(now)[1]
    return [end - timedelta(weeks=offset) for offset in (3, 2, 1, 0)]


MONTHLY_STORIES = (
    ("시장에 갔던 이야기를 들려주실래요?", "시장 골목에서 따뜻한 호떡을 사 먹었어요.", "GOOD"),
    ("오늘 산책길은 어땠어요?", "공원 벤치에 앉아 바람에 흔들리는 나뭇잎을 봤어요.", "SO_SO"),
    ("요즘 무엇을 만들고 계세요?", "오랜만에 뜨개질을 꺼내 목도리를 몇 줄 떴어요.", "GOOD"),
    ("집에서 어떤 하루를 보내셨어요?", "창가에 앉아 라디오를 듣고 화분에 물을 줬어요.", "SO_SO"),
)


def fill_monthly(db: Session, room_id: int, weeks: list[datetime]) -> dict[str, int]:
    room = db.get(FamilyRoom, room_id, with_for_update=True)
    if room is None or room.status != "ACTIVE":
        raise ValueError("가족방이 없거나 닫혀 있어 시연 자료를 넣지 않았어요")

    counts = {"sessions": 0, "diaries": 0, "weekly_summaries": 0}
    for end in weeks:
        for index, days_before in enumerate((5, 2)):
            at = (end - timedelta(days=days_before)).replace(hour=10)
            day = at.date()
            question, story, mood = MONTHLY_STORIES[(day.toordinal() // 7 + index) % len(MONTHLY_STORIES)]
            key = f"haru-monthly-demo:{room_id}:{day.isoformat()}"
            session = pg_insert(TalkSession).values(
                session_id=uuid.uuid5(uuid.NAMESPACE_URL, f"{key}:talk"),
                room_id=room_id,
                kind="MEMORY",
                input_mode="VOICE",
                started_at=at,
                ended_at=at + timedelta(minutes=2),
                end_reason="COMPLETED",
                turn_count=2,
                duration_sec=120,
                emotion_flag="NONE",
                turns=[
                    {"turn_no": 1, "speaker": "AI", "text": question, "created_at": at.isoformat()},
                    {
                        "turn_no": 2,
                        "speaker": "ELDER",
                        "text": story,
                        "created_at": (at + timedelta(seconds=10)).isoformat(),
                        "reply_to_turn_no": 1,
                    },
                ],
            )
            diary = pg_insert(Diary).values(
                room_id=room_id,
                author_type="ELDER",
                body=story,
                mood=mood,
                illustration_type="NONE",
                request_id=uuid.uuid5(uuid.NAMESPACE_URL, f"{key}:diary"),
                posted_at=at.replace(hour=18),
            )
            counts["sessions"] += (
                db.execute(session.on_conflict_do_nothing().returning(TalkSession.session_id)).scalar_one_or_none()
                is not None
            )
            counts["diaries"] += (
                db.execute(diary.on_conflict_do_nothing().returning(Diary.diary_id)).scalar_one_or_none() is not None
            )
        counts["weekly_summaries"] += weekly.refresh(db, room_id, end)
    return counts


CARE_SCENARIOS = {
    "lonely": ("UCLA3", [2, 2, 2], "LONELY", "혼자 있는 시간이 길어서 쓸쓸해요."),
    "worry": ("GAD7", [2] * 7, "MOOD", "요즘 걱정이 떠나질 않아요."),
    "low": ("PHQ9", [0, 2, 0, 2, 1, 0, 0, 0, 0], "MOOD", "요즘 마음이 가라앉아요."),
    "usual": None,
}


def fill_care_demo(db: Session, room_id: int, now: datetime, scenario: str) -> dict[str, int]:
    """전용 시연 방에만 지난주 활동 근거를 추가한다. 같은 자료는 한 번만 넣는다."""
    room = db.get(FamilyRoom, room_id, with_for_update=True)
    if not room or room.status != "ACTIVE" or not room.elder_name.startswith("돌봄시연"):
        raise ValueError("어르신 이름이 '돌봄시연'으로 시작하는 활성 전용 방에서만 실행할 수 있어요")
    _, end, week = weekly.window(now)
    at = datetime.combine(week + timedelta(days=2), time(10), tzinfo=TZ)
    key = uuid.uuid5(uuid.NAMESPACE_URL, f"haru-care-demo:{room_id}:{week}:{scenario}")
    fixture = CARE_SCENARIOS[scenario]
    activity = offer = row = None
    said = "오늘은 산책길에 꽃을 봤어요."
    if fixture:
        kind, answers, topic, said = fixture
        total = score(kind, answers)
        db.execute(
            pg_insert(MoodCheck)
            .values(
                room_id=room_id,
                check_date=at.date(),
                kind=kind,
                answers=answers,
                total=total,
                level=check_level(total, kind),
            )
            .on_conflict_do_nothing(constraint="uq_mood_checks_room_id_check_date_kind_game")
        )
        check = db.scalar(
            select(MoodCheck).where(
                MoodCheck.room_id == room_id, MoodCheck.kind == kind, MoodCheck.check_date == at.date()
            )
        )
        if check.answers != answers:
            raise ValueError("시연 날짜에 기존 검사 결과가 있어요")
        activity = care.offer_for_check(db, check)
        offer = check.check_id
        row = care.lock_day(db, room_id, at.date())
        if row.asked_at is None and row.topic == topic:
            row.asked_at = at
            row.reaction = "SAME"
            row.numbers = {**row.numbers, "chat_checkin": True}
    first = {"turn_no": 1, "speaker": "AI", "text": "요즘 어떻게 지내세요?", "created_at": at.isoformat()}
    if activity:
        first.update(activity=activity, activity_offer=offer)
    if row and row.asked_at == at:
        first.update(care=row.topic, care_id=row.care_id)
    added = db.execute(
        pg_insert(TalkSession)
        .values(
            session_id=key,
            room_id=room_id,
            kind="CHAT",
            input_mode="VOICE",
            started_at=at,
            ended_at=at + timedelta(minutes=1),
            end_reason="COMPLETED",
            turn_count=2,
            turns=[
                first,
                {
                    "turn_no": 2,
                    "speaker": "ELDER",
                    "text": said,
                    "created_at": (at + timedelta(seconds=10)).isoformat(),
                    "reply_to_turn_no": 1,
                },
                {
                    "turn_no": 3,
                    "speaker": "AI",
                    "text": "이야기해 주셔서 고마워요.",
                    "created_at": (at + timedelta(seconds=20)).isoformat(),
                    **({"activity_participated": True} if activity else {}),
                },
            ],
        )
        .on_conflict_do_nothing()
        .returning(TalkSession.session_id)
    ).scalar_one_or_none()
    weekly.build(db, room_id, end + timedelta(seconds=1))
    return {"sessions": int(added is not None)}


def main() -> None:
    parser = argparse.ArgumentParser(description="기존 자료를 보존하며 시연용 지난 기록을 넣습니다.")
    parser.add_argument("--room-id", type=int, required=True)
    parser.add_argument("--force", action="store_true")
    monthly_mode = parser.add_mutually_exclusive_group()
    monthly_mode.add_argument("--monthly-preview", action="store_true", help="DB 연결 없이 최근 4주 작업 범위 보기")
    monthly_mode.add_argument("--monthly-apply", action="store_true", help="최근 4주 기록과 집계 저장")
    monthly_mode.add_argument("--care-scenario", choices=CARE_SCENARIOS, help="로컬 전용 방에 돌봄 시연 자료 추가")
    parser.add_argument("--as-of", type=datetime.fromisoformat, help="4주 범위 기준 시각 (시간대 생략 시 한국 시간)")
    args = parser.parse_args()
    if args.as_of is not None and not (args.monthly_preview or args.monthly_apply or args.care_scenario):
        parser.error("--as-of는 4주 시연 모드에서만 사용할 수 있어요")
    now = args.as_of or now_kst()
    if now.tzinfo is None:
        now = now.replace(tzinfo=TZ)
    if args.monthly_preview or args.monthly_apply:
        weeks = completed_weeks(now)
        print(f"방 {args.room_id}")
        for end in weeks:
            print(f"{(end - timedelta(days=6)).date()} ~ {end.date()}: 대화 2건, 일기 2건, 주간 집계·AI 요약")
        if args.monthly_preview:
            return
    if args.care_scenario and (
        not settings.is_dev or make_url(settings.DATABASE_URL).host not in ("localhost", "127.0.0.1", "::1")
    ):
        parser.exit(1, "돌봄 시연 자료는 로컬 개발 DB에서만 넣을 수 있어요\n")
    if not settings.is_dev and not args.force:
        parser.exit(1, "APP_ENV=deploy에서는 --force를 붙여야 시연 자료를 넣을 수 있어요\n")
    with SessionLocal() as db:
        try:
            if args.care_scenario:
                counts = fill_care_demo(db, args.room_id, now, args.care_scenario)
            elif args.monthly_apply:
                counts = fill_monthly(db, args.room_id, weeks)
                db.commit()
                # 네 주 모두 카드·결론을 채운다. 이미 AI 를 부른 주는 summarize 가 건너뛴다. 알림은 보내지 않는다
                for end in weeks:
                    summarize(db, args.room_id, weekly.window(end)[2])
            else:
                counts = fill(db, args.room_id, now)
        except ValueError as exc:
            parser.exit(1, f"{exc}\n")
    print(f"방 {args.room_id} 날짜 {now.date()}")
    for kind, count in counts.items():
        print(f"{kind}: {count}")


if __name__ == "__main__":
    main()
