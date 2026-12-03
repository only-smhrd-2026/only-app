"""시연 방에 이야기 파일(JSON)대로 지난 몇 주 기록을 넣는다 (12/16 발표 시연).

    python -m scripts.demo_story --room-id 14 --story story.json --photos DIR [--reset] [--no-ai] [--force]

이야기 파일과 사진은 저장소 밖에 둔다(가족 얼굴 사진). 이야기 파일 모양은 설계자료/시연사진/story_kimsunja.py.
- 가족은 RoomMember.nickname 으로 찾는다. 이야기에 나온 호칭이 방에 없으면 멈춘다.
- 돌봄 일지(care.plan)·주간 집계(weekly.refresh)·주간 AI·회상 카드·가족 소식 한 줄·사진 분류·지난 이야기는
  앱 함수를 그대로 부른다. --no-ai 면 AI 를 부르지 않는다(로컬 시험).
- 지난 알림은 알림 목록에만 넣는다 — 가족 폰이 울리지 않는다.
- --reset 은 이 방의 대화·일기·사진·알림·집계를 지우고 다시 넣는다. 가족·기기 연결은 그대로.
"""

import argparse
import json
import uuid
from datetime import date, datetime, time, timedelta
from pathlib import Path

from sqlalchemy import delete, select, update
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.ai import classify, image, memory_card, news, story
from app.ai.coach import BODY_CLOSING
from app.ai.weekly import summarize
from app.config import TZ, WEEKLY_HOUR, now_kst, settings
from app.db import SessionLocal
from app.models import (
    CareDay,
    DailyPick,
    Diary,
    FamilyAsk,
    FamilyRoom,
    MoodCheck,
    Notification,
    Photo,
    RoomMember,
    StoryFact,
    TalkSession,
    UrgentAlert,
    WeeklySummary,
)
from app.routers.mood import LOW_DAYS_TITLE, check_level, score
from app.routers.photos import to_jpeg
from app.services import alerts, care, storage, weekly

# 안부 질문 — 실제로는 AI 가 만든다. 시연 기록은 주제마다 한 문장
CARE_ASK = {
    "SLEEP": "어젯밤엔 잠은 좀 주무셨어요?",
    "APPETITE": "요즘 입맛 없다고 하셨잖아요. 오늘은 좀 드셨어요?",
    "LONELY": "요즘 적적하다고 하셨죠. 오늘은 마음이 좀 어떠세요?",
    "MOOD": "요즘 마음이 좀 어떠세요?",
    "ENERGY": "기운이 없다고 하셨잖아요. 오늘은 좀 어떠세요?",
    "INTEREST": "요즘 하고 싶은 일은 좀 생기셨어요?",
}
DIARY_ASK = ["오늘 하루는 어떠셨어요?", "그랬군요. 또 어떤 일이 있었어요?", "그때 마음은 어떠셨어요?"]
CLOSE = "오늘도 좋은 이야기 들려주셔서 고마워요. 내일 또 만나요."
DIARY_CLOSE = "오늘 이야기로 일기를 써 드릴게요."


def at(day: date, hhmm: str) -> datetime:
    return datetime.combine(day, time.fromisoformat(hhmm), tzinfo=TZ)


def ts(s: str) -> datetime:
    return datetime.fromisoformat(s).replace(tzinfo=TZ)


class Filler:
    def __init__(self, db: Session, room: FamilyRoom, data: dict, photo_dir: Path, ai: bool):
        self.db, self.room, self.data, self.dir, self.ai = db, room, data, photo_dir, ai
        rows = db.scalars(select(RoomMember).where(RoomMember.room_id == room.room_id, RoomMember.removed_at.is_(None)))
        self.uid = {m.nickname: m.user_id for m in rows}
        missing = set(data["members"]) - set(self.uid)
        if missing:
            raise SystemExit(f"방에 없는 호칭: {sorted(missing)} — 가족이 이 호칭으로 들어와야 해요")
        self.joined = {self.uid[n]: ts(t) for n, t in data["members"].items()}
        self.photo: dict[str, Photo] = {}
        self.today = now_kst().date()

    # ── 공통
    def notify(self, kind, title, body, link, sent, link_id=None):
        """지난 알림 — 목록에만. 어제 것까지는 읽음으로."""
        for uid, joined in self.joined.items():
            if joined <= sent:
                read = sent + timedelta(minutes=20) if sent.date() < self.today - timedelta(days=1) else None
                self.db.add(
                    Notification(
                        room_id=self.room.room_id,
                        target_type="FAMILY",
                        target_user_id=uid,
                        kind=kind,
                        title=title,
                        body=body and body[:200],
                        link_screen=link,
                        link_id=link_id,
                        sent_at=sent,
                        read_at=read,
                    )
                )

    def reactions(self, items, when: datetime) -> list[dict]:
        out = []
        for n, (nick, kind, *text) in enumerate(items):
            r_at = when + timedelta(minutes=30 + 25 * n)
            r = {"by": "FAMILY", "user_id": self.uid[nick], "kind": kind, "at": r_at.isoformat()}
            if text:
                r["text"] = text[0]
            if r_at.date() < self.today - timedelta(days=1):  # 그저께 것까지는 어르신이 들으셨다
                r["heard_at"] = (r_at + timedelta(hours=14)).isoformat()
            out.append(r)
        return out

    def talk(self, kind, start, qa, *, photo_id=None, pick_id=None, first=None, close=None, low=(), body=False):
        """대화 한 번. qa = [[AI 질문, 어르신 답], ...], low = 기운 없는 답의 qa 번호(다음 AI 턴에 signal LOW)."""
        s = TalkSession(
            session_id=uuid.uuid4(),
            room_id=self.room.room_id,
            kind=kind,
            pick_id=pick_id,
            photo_id=photo_id,
            input_mode="VOICE",
            started_at=start,
        )
        turns, t = [], start

        def add(speaker, text, **f):
            nonlocal t
            n = len(turns) + 1
            turns.append({"turn_no": n, "speaker": speaker, "text": text, "created_at": t.isoformat(), **f})
            t += timedelta(seconds=20 + len(text) // 2)

        def said(text):
            add("ELDER", text, reply_to_turn_no=len(turns), input_type="VOICE", stt_confidence=0.93)

        was_low = False
        if first:
            ask_text, fields, answer = first
            add("AI", ask_text, question_type="RECALL", **fields)
            said(answer)
        for i, (q, a) in enumerate(qa):
            add("AI", q, question_type="RECALL", **({"signal": "LOW"} if was_low else {}))
            said(a)
            was_low = i in low
        if body:
            add("AI", BODY_CLOSING.text, question_type="CLOSING", urgent="BODY")
        else:
            add("AI", close or CLOSE, question_type="CLOSING", **({"signal": "LOW"} if was_low else {}))
        s.turns = turns
        s.turn_count = sum(1 for x in turns if x["speaker"] == "AI" and x["question_type"] != "CLOSING")
        s.ended_at = t
        s.end_reason = "COMPLETED"
        s.duration_sec = int((t - start).total_seconds())
        s.emotion_flag = "LOW" if low else "NONE"
        self.db.add(s)
        self.db.flush()
        return s

    # ── 처음 한 번
    def setup(self):
        room = self.room
        room.created_at = ts(self.data["room_created"])
        room.device_connected_at = ts(self.data["device_connected"])
        for m in self.db.scalars(select(RoomMember).where(RoomMember.room_id == room.room_id)):
            if m.user_id in self.joined:
                m.joined_at = self.joined[m.user_id]
        checks = [at(date.fromisoformat(d), c["at"]) for d, v in self.data["days"].items() for c in v.get("check", [])]
        room.mood_check_consent_at = min(checks) if checks else None
        connected = f"{room.elder_name} 님 기기가 연결됐어요"
        self.notify("DEVICE_CONNECTED", connected, None, "GROUP_002", room.device_connected_at)
        batches: dict[tuple, list] = {}  # (올린 사람, 시각) → [묶음 id, 다음 번호] — 업로드 화면과 같은 저장 이름
        for key, p in self.data["photos"].items():
            # 촬영일은 버린다 — 옛날 사진을 폰으로 다시 찍은 파일이 많다
            jpeg, _ = to_jpeg((self.dir / p["file"]).read_bytes())
            b = batches.setdefault((p["by"], p["at"]), [uuid.uuid4(), 0])
            batch, b[1] = b[0], b[1] + 1
            obj = f"rooms/{room.room_id}/{batch}/{b[1] - 1}.jpg"
            storage.put(obj, jpeg)
            row = Photo(
                room_id=room.room_id,
                uploaded_by=self.uid[p["by"]],
                upload_batch_id=batch,
                object_key=obj,
                # 찍은 날이 있으면 그달 묶음, 없으면 연도만 = 사진첩 '옛날 사진'(누런 필터) — 업로드 화면과 같은 규칙
                taken_at=date.fromisoformat(p["taken"]) if p.get("taken") else None,
                taken_year=None if p.get("taken") else p["year"],
                caption=p["caption"],
                people_note=p["people"],
                source=p["source"],
                uploaded_at=ts(p["at"]),
            )
            self.db.add(row)
            self.photo[key] = row
        self.db.flush()
        print("사진", len(self.photo))

    # ── 하루
    def day(self, day: date, v: dict, spare: list[str]):
        db, rid = self.db, self.room.room_id
        plan = care.plan(db, rid, day, prune=False)
        for c in v.get("check", []):
            self.check(day, c)
        for m in v.get("memory", []):
            self.memory(day, m, plan, "MEMORY")
        if not v.get("memory"):
            ready = [k for k in spare if self.photo[k].uploaded_at < at(day, "08:00")] or spare  # 그날 이미 올라온 사진
            photo = self.photo[ready[day.toordinal() % len(ready)]]
            db.add(
                DailyPick(
                    room_id=rid, pick_date=day, photo_id=photo.photo_id, status="EXPIRED", selected_at=at(day, "08:00")
                )
            )
        for m in v.get("album", []):
            self.memory(day, m, None, "ALBUM")
        for c in v.get("chat", []):
            self.chat(day, c)
        for f in v.get("family", []):
            self.family(day, f)
        if a := v.get("ask"):
            asked = at(day, a["at"])
            db.add(FamilyAsk(room_id=rid, user_id=self.uid[a["by"]], question=a["question"], created_at=asked))
        if d := v.get("diary"):
            self.diary(day, d)
        db.flush()
        self.low_days(day)
        if day.weekday() == 6:
            self.week(day)

    def memory(self, day, m, plan, kind):
        db, rid = self.db, self.room.room_id
        start = at(day, m["at"])
        photo = self.photo[m["photo"]]
        pick = None
        if kind == "MEMORY":
            pick = DailyPick(
                room_id=rid,
                pick_date=day,
                photo_id=photo.photo_id,
                status="COMPLETED",
                shown_count=1,
                selected_at=at(day, "08:00"),
            )
            db.add(pick)
            db.flush()
        first = ask = None
        if m["care"]:
            if plan is not None and plan.topic:
                text = CARE_ASK.get(plan.topic, CARE_ASK["MOOD"])
                first = (text, {"care": plan.topic, "care_id": plan.care_id}, m["care"][0])
                plan.asked_at, plan.reaction = start, m["care"][1]
            else:
                print(f"  {day} 안부 주제 없음 — 안부 질문 뺌")
        if m["ask"]:
            ask = db.scalar(
                select(FamilyAsk)
                .where(FamilyAsk.room_id == rid, FamilyAsk.session_id.is_(None))
                .order_by(FamilyAsk.ask_id)
            )
            nick = next(n for n, u in self.uid.items() if u == ask.user_id)
            first = (f"{nick}가 여쭤봐 달래요. {ask.question}", {"ask_id": ask.ask_id}, m["ask"])
        s = self.talk(
            kind,
            start,
            m["qa"],
            photo_id=photo.photo_id,
            pick_id=pick and pick.pick_id,
            first=first,
            close=m["close"],
            low=m["low"],
        )
        if pick:
            pick.completed_session_id, pick.completed_at = s.session_id, s.ended_at
        if ask:
            ask.session_id, ask.answer = s.session_id, m["ask"][:120]
            ask.answered_at = datetime.fromisoformat(s.turns[1]["created_at"])
            title = f"{self.room.elder_honorific}께서 부탁하신 질문에 답하셨어요"
            self.notify("ASK_ANSWERED", title, ask.answer, "WEEKLY_001", s.ended_at)
        s.reactions = self.reactions(m["card"], s.ended_at)

    def chat(self, day, c):
        s = self.talk("CHAT", at(day, c["at"]), c["qa"], close=c["close"], low=c["low"], body=bool(c["urgent"]))
        if u := c["urgent"]:
            said_at = datetime.fromisoformat(s.turns[-2]["created_at"])
            self.db.add(
                UrgentAlert(
                    room_id=self.room.room_id,
                    session_id=s.session_id,
                    kind="BODY",
                    created_at=said_at,
                    acked_by=self.uid[u["by"]],
                    acked_at=said_at + timedelta(minutes=u["min"]),
                )
            )
            title, text = alerts.TEXTS["BODY"]
            self.notify("MOOD_URGENT", title, text.format(who=alerts._who(self.room)), "HOME_001", said_at)

    def check(self, day, c):
        when = at(day, c["at"])
        total = score(c["kind"], c["answers"])
        level = check_level(total, c["kind"])
        self.db.add(
            MoodCheck(
                room_id=self.room.room_id,
                check_date=day,
                kind=c["kind"],
                answers=c["answers"],
                total=total,
                level=level,
                created_at=when,
            )
        )
        if c["kind"] == "PHQ9" and c["answers"][8]:  # 9번 문항 — 마음 위급 (routers/mood 와 같다)
            ack = c.get("ack")
            self.db.add(
                UrgentAlert(
                    room_id=self.room.room_id,
                    kind="MOOD",
                    created_at=when,
                    acked_by=self.uid[ack["by"]] if ack else None,
                    acked_at=when + timedelta(minutes=ack["min"]) if ack else None,
                )
            )
            title, text = alerts.CHECK_TEXT
            self.notify("MOOD_URGENT", title, text.format(who=alerts._who(self.room)), "HOME_001", when)

    def family(self, day, f):
        when = at(day, f["at"])
        photo = self.photo[f["photo"]] if f["photo"] else None
        d = Diary(
            room_id=self.room.room_id,
            author_type="FAMILY",
            author_user_id=self.uid[f["by"]],
            photo_id=photo and photo.photo_id,
            body=f["body"],
            mood="GOOD",
            illustration_type="PHOTO" if photo else "NONE",
            request_id=uuid.uuid4(),
            posted_at=when,
        )
        if day < self.today - timedelta(days=1):  # 어제 것은 아직 안 들으셨다 — 할머니 화면 가족 소식에 남는다
            d.elder_read_at = when + timedelta(hours=13)
            d.reactions = [{"by": "ELDER", "kind": "LIKE", "at": d.elder_read_at.isoformat()}]
        self.db.add(d)

    def diary(self, day, d):
        db, room = self.db, self.room
        when = at(day, d["at"])
        lines = [x.strip() + "." for x in d["body"].split(".") if x.strip()]
        qa = [[DIARY_ASK[min(i, 2)], line] for i, line in enumerate(lines)]
        s = self.talk("DIARY", when - timedelta(minutes=6), qa, close=DIARY_CLOSE)
        kind, key, spec = "NONE", None, None
        if d["draw"]:
            spec = {"objects": d["draw"], "seed": s.session_id.int % 2**31}
            data = image.generate(spec, spec["seed"]) if self.ai else None
            if data:
                key = f"rooms/{room.room_id}/{s.session_id}.jpg"
                storage.put(key, data)
                kind = "AI_DRAWING"
        reactions = self.reactions(d["react"], when)
        row = Diary(
            room_id=room.room_id,
            author_type="ELDER",
            session_id=s.session_id,
            body=d["body"],
            mood=d["mood"],
            illustration_type=kind,
            illustration_key=key,
            draw_spec=spec if key else None,
            request_id=uuid.uuid4(),
            posted_at=when,
            family_read_by=sorted({r["user_id"] for r in reactions}),
            reactions=reactions,
        )
        db.add(row)
        db.flush()
        title = f"{room.elder_name} {room.elder_honorific} 일기가 왔어요"
        self.notify("DIARY_POSTED", title, d["body"][:100], "HOME_002", when, link_id=row.diary_id)

    def low_days(self, day):
        """7일 안에 기운 없는 날이 2일이면 안부 알림 1건 — 7일에 한 번 (sessions 의 MOOD_LOW_2D 와 같은 기준)."""
        db, rid = self.db, self.room.room_id
        since = at(day - timedelta(days=6), "00:00")
        lows = db.scalars(
            select(TalkSession.started_at).where(
                TalkSession.room_id == rid,
                TalkSession.emotion_flag == "LOW",
                TalkSession.started_at >= since,
                TalkSession.started_at < at(day + timedelta(days=1), "00:00"),
            )
        ).all()
        dates = {x.astimezone(TZ).date() for x in lows}
        if len(dates) < 2 or day not in dates:
            return
        sent = db.scalar(
            select(Notification.notification_id)
            .where(Notification.room_id == rid, Notification.kind == "MOOD_LOW_2D", Notification.sent_at >= since)
            .limit(1)
        )
        if sent is None:
            who = alerts._who(self.room)
            body = f"{who}께서 요즘 기운이 없어 보이는 날이 있었어요. 무슨 말씀을 하셨는지는 전하지 않아요."
            self.notify("MOOD_LOW_2D", LOW_DAYS_TITLE, body, "HOME_001", max(lows) + timedelta(minutes=10))
            db.flush()

    def week(self, sunday):
        """일요일 저녁 — 주간 집계·AI·도착 알림 (scheduler.weekly_summaries 와 같은 순서)."""
        db, rid = self.db, self.room.room_id
        end = at(sunday, f"{WEEKLY_HOUR:02d}:00")
        weekly.refresh(db, rid, end + timedelta(minutes=1))
        monday = sunday - timedelta(days=6)
        if self.ai:
            db.commit()
            summarize(db, rid, monday)
        row = db.scalar(select(WeeklySummary).where(WeeklySummary.room_id == rid, WeeklySummary.week_start == monday))
        if row is not None:
            row.generated_at = row.published_at = end + timedelta(minutes=5)
            title = f"{self.room.elder_name} 님의 이번 주 이야기가 도착했어요"
            self.notify("WEEKLY_READY", title, None, "WEEKLY_001", row.published_at)
        db.commit()
        print("주간", monday, row.model_version if row is not None else "줄 없음")

    # ── 다 넣은 뒤 AI
    def after(self, days: list[date]):
        db, rid = self.db, self.room.room_id
        n = 0
        for p in self.photo.values():
            n += classify.classify(p)
            db.commit()
        print("사진 분류", n, "/", len(self.photo))
        cards = db.scalars(
            select(TalkSession).where(TalkSession.room_id == rid, TalkSession.kind.in_(["MEMORY", "ALBUM"]))
        ).all()
        made = 0
        for s in cards:
            text = memory_card.summarize(db, s)
            if text is not None:
                s.family_summary = text or None
                made += 1
            db.commit()
        print("회상 카드", made, "/", len(cards))
        fam = db.scalars(select(Diary.diary_id).where(Diary.room_id == rid, Diary.author_type == "FAMILY")).all()
        for diary_id in fam:
            news.make_line(diary_id)
        print("가족 소식 한 줄", len(fam))
        for day in days[-2:]:  # 오늘 첫 대화가 어제·그저께 이야기를 이어 묻게
            print("지난 이야기", day, story.extract(db, rid, day))
            db.commit()


def reset(db: Session, room_id: int) -> None:
    keys = list(db.scalars(select(Photo.object_key).where(Photo.room_id == room_id)))
    keys += db.scalars(
        select(Diary.illustration_key).where(
            Diary.room_id == room_id, Diary.illustration_type == "AI_DRAWING", Diary.illustration_key.is_not(None)
        )
    ).all()
    db.execute(update(DailyPick).where(DailyPick.room_id == room_id).values(completed_session_id=None))
    for model in (
        StoryFact,
        FamilyAsk,
        UrgentAlert,
        Diary,
        TalkSession,
        DailyPick,
        CareDay,
        WeeklySummary,
        Notification,
        MoodCheck,
        Photo,
    ):
        db.execute(delete(model).where(model.room_id == room_id))
    db.commit()
    for k in keys:
        try:
            storage.delete(k)
        except Exception as e:  # 기록은 이미 지웠다 — 남은 파일은 저장소 정리 몫
            print("저장소 지우기 실패", k, type(e).__name__)
    print("지움: 파일", len(keys))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--room-id", type=int, required=True)
    parser.add_argument("--story", type=Path, required=True)
    parser.add_argument("--photos", type=Path, required=True)
    parser.add_argument("--reset", action="store_true")
    parser.add_argument("--no-ai", action="store_true")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    local = make_url(settings.DATABASE_URL).host in ("localhost", "127.0.0.1", "::1")
    if (not settings.is_dev or not local) and not args.force:
        parser.exit(1, "운영 DB 에는 --force 를 붙여야 넣을 수 있어요\n")
    data = json.loads(args.story.read_text("utf-8"))
    days = sorted(date.fromisoformat(d) for d in data["days"])
    with SessionLocal() as db:
        room = db.get(FamilyRoom, args.room_id)
        if room is None or room.elder_name != data["elder_name"]:
            raise SystemExit(f"방 {args.room_id} 어르신 이름이 {data['elder_name']} 이 아니에요")
        has = db.scalar(select(TalkSession.session_id).where(TalkSession.room_id == room.room_id).limit(1))
        if has and not args.reset:
            raise SystemExit("이 방에 이미 대화가 있어요 — 다시 넣으려면 --reset")
        if days[-1] >= now_kst().date():
            raise SystemExit("이야기 마지막 날이 오늘이거나 뒤예요 — 어제까지만 넣어요")
        if args.reset:
            reset(db, room.room_id)
        f = Filler(db, room, data, args.photos, ai=not args.no_ai)
        f.setup()
        used = {m["photo"] for v in data["days"].values() for m in v.get("memory", []) + v.get("album", [])}
        spare = [k for k, p in data["photos"].items() if p["source"] == "FAMILY" and k not in used]
        db.commit()
        for day in days:
            f.day(day, data["days"][day.isoformat()], spare or [next(iter(f.photo))])
            db.commit()
        print("날짜", days[0], "~", days[-1], len(days), "일")
        if f.ai:
            f.after(days)
        db.commit()


if __name__ == "__main__":
    main()
