"""12/3 기억력 놀이 적응형 추천·난이도(규칙, D139) — 놀이 종류·난이도 저장, 다음 난이도, 권할 놀이."""

from datetime import date

from sqlalchemy import select

from app.db import SessionLocal
from app.models import MoodCheck
from tests.conftest import setup_elder


def _played(room_id, day, game, level, total):
    with SessionLocal() as db:
        db.add(
            MoodCheck(
                room_id=room_id,
                check_date=date(2026, 11, day),
                kind="MEMGAME",
                answers=[total],
                total=total,
                level="USUAL",
                game=game,
                game_level=level,
            )
        )
        db.commit()


def _next(client):
    r = client.get("/api/elder/memory-game")
    assert r.status_code == 200, r.text
    return r.json()


def test_level_goes_up_after_two_full_scores_and_down_after_one_or_less(client):
    room_id = setup_elder(client)["room_id"]
    assert _next(client) == {"game": "WORDS", "levels": {"WORDS": 1, "PAIRS": 1, "MISSING": 1, "ORDER": 1}}
    _played(room_id, 20, "PAIRS", 1, 3)
    assert _next(client)["levels"]["PAIRS"] == 1  # 한 번은 아직
    _played(room_id, 21, "PAIRS", 1, 3)
    assert _next(client)["levels"]["PAIRS"] == 2
    _played(room_id, 22, "PAIRS", 2, 3)
    assert _next(client)["levels"]["PAIRS"] == 2  # 새 단계에서 다시 두 번
    _played(room_id, 23, "PAIRS", 2, 1)
    assert _next(client)["levels"]["PAIRS"] == 1
    _played(room_id, 24, "PAIRS", 1, 0)
    assert _next(client)["levels"]["PAIRS"] == 1  # 1 아래로는 안 내려간다


def test_recommends_unplayed_then_oldest_game(client):
    room_id = setup_elder(client)["room_id"]
    for day, game in ((20, "WORDS"), (21, "PAIRS"), (22, "MISSING")):
        _played(room_id, day, game, 1, 2)
    assert _next(client)["game"] == "ORDER"  # 안 해 본 것 먼저
    _played(room_id, 23, "ORDER", 1, 2)
    assert _next(client)["game"] == "WORDS"  # 다 해 봤으면 가장 오래 안 하신 것


def test_different_games_same_day_are_both_saved_and_same_game_once(client):
    room_id = setup_elder(client)["room_id"]
    for game in ("WORDS", "PAIRS", "PAIRS"):
        body = {"kind": "MEMGAME", "answers": [2], "game": game, "game_level": 1}
        assert client.post("/api/elder/mood-check", json=body).status_code == 200
    with SessionLocal() as db:
        games = db.scalars(select(MoodCheck.game).where(MoodCheck.room_id == room_id).order_by(MoodCheck.check_id))
        assert list(games) == ["WORDS", "PAIRS"]
    # 체크는 놀이 칸이 없다 — 하루 1줄 그대로, 놀이 칸을 보내면 거절
    bad = {"kind": "UCLA3", "answers": [0, 0, 0], "game": "WORDS"}
    assert client.post("/api/elder/mood-check", json=bad).status_code == 422
    big = {"kind": "MEMGAME", "answers": [2], "game": "WORDS", "game_level": 4}
    assert client.post("/api/elder/mood-check", json=big).status_code == 422
