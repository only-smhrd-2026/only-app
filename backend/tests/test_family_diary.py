"""가족 일기 올리기 (POST /rooms/{id}/diaries, FR-DI-008): 같은 가족방 + 같은 request_id 는 일기 1개."""

import uuid

from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import Diary, FamilyRoom, RoomMember
from tests.conftest import add_photos, make_room, setup_elder, signup


def _post(client, room_id, **extra):
    data = {"request_id": str(uuid.uuid4()), "body": "오늘 공원을 걸었어요.", "mood": "GOOD"} | extra
    return client.post(f"/api/rooms/{room_id}/diaries", json=data)


def _count(request_id):
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(Diary).where(Diary.request_id == uuid.UUID(request_id)))


def test_same_request_twice_makes_one_diary(client):
    signup(client)
    room_id = make_room(client)["room_id"]
    request_id = str(uuid.uuid4())
    first = _post(client, room_id, request_id=request_id)
    second = _post(client, room_id, request_id=request_id, body="다른 글")
    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    assert first.json()["diary_id"] == second.json()["diary_id"]
    assert second.json()["body"] == "오늘 공원을 걸었어요."  # 처음 글 그대로
    assert _count(request_id) == 1


def test_three_a_day_per_person(client):
    """한 사람·한 방 하루 3편 (11/30 실사용 ④) — 4편째는 429, 앞서 보낸 것을 같은 번호로 다시 보내면 그대로 돌려준다."""
    signup(client)
    room_id = make_room(client)["room_id"]
    ids = [str(uuid.uuid4()) for _ in range(3)]
    sent = [_post(client, room_id, request_id=i) for i in ids]
    assert all(r.status_code == 201 for r in sent), [r.text for r in sent]
    fourth = _post(client, room_id)
    assert fourth.status_code == 429, fourth.text
    assert fourth.json()["code"] == "FAMILY_DIARY_LIMIT"
    again = _post(client, room_id, request_id=ids[0])
    assert again.status_code == 201, again.text


def test_response_shape(client):
    signup(client)
    room_id = make_room(client)["room_id"]
    d = _post(client, room_id, body="  오늘 공원을 걸었어요.  ").json()
    assert d["author_type"] == "FAMILY"
    assert d["author_name"] == "테스터"
    assert d["body"] == "오늘 공원을 걸었어요."
    assert d["read_by_me"] is True
    assert d["illustration_type"] == "NONE"


def test_same_request_in_two_rooms_makes_two(client):
    signup(client)
    rooms = [make_room(client)["room_id"], make_room(client)["room_id"]]
    request_id = str(uuid.uuid4())
    ids = {_post(client, r, request_id=request_id).json()["diary_id"] for r in rooms}
    assert len(ids) == 2
    assert _count(request_id) == 2


def test_elder_sees_family_diary(client):
    room_id = setup_elder(client)["room_id"]
    diary_id = _post(client, room_id).json()["diary_id"]
    news = client.get("/api/elder/family-news").json()["diaries"]
    assert [d["diary_id"] for d in news] == [diary_id]
    assert client.get("/api/elder/home").json()["unread_family_news"] == 1


def test_login_and_member_required(client):
    assert _post(client, 1).status_code == 401
    signup(client)
    room_id = make_room(client)["room_id"]
    r = _post(client, room_id + 999)
    assert r.status_code == 404
    assert r.json()["code"] == "ROOM_NOT_FOUND"
    signup(client)  # 다른 계정으로 로그인
    r = _post(client, room_id)
    assert r.status_code == 404
    assert r.json()["code"] == "ROOM_NOT_FOUND"


def test_bad_body_and_mood(client):
    signup(client)
    room_id = make_room(client)["room_id"]
    blank = _post(client, room_id, body="   ")
    assert blank.status_code == 422
    assert blank.json()["detail"] == "일기 내용을 적어 주세요"
    assert _post(client, room_id, body="가" * 2001).status_code == 422
    assert _post(client, room_id, mood="HAPPY").status_code == 422


def test_photo_must_be_my_family_diary_photo_in_this_room(client):
    """이 방에서 내가 올린 가족 일기 사진만 붙는다 — 남의 방·추억 사진·다른 가족 사진은 없는 것처럼 (11/18 다듬기)."""
    from tests.test_photo_delete import upload

    signup(client)
    room_id, other_id = make_room(client)["room_id"], make_room(client)["room_id"]
    mine = upload(client, room_id, "FAMILY_DIARY")["photo_id"]
    other_room = upload(client, other_id, "FAMILY_DIARY")["photo_id"]
    memory = add_photos(room_id, 1)[0]  # 추억 사진(FAMILY)
    ok = _post(client, room_id, photo_id=mine)
    assert ok.status_code == 201, ok.text
    assert ok.json()["illustration_type"] == "PHOTO"
    for bad_id in (other_room, memory):
        bad = _post(client, room_id, photo_id=bad_id)
        assert bad.status_code == 404 and bad.json()["code"] == "PHOTO_NOT_FOUND"
    # 같은 방의 다른 가족은 내 가족 일기 사진 번호로 일기를 못 쓴다 → 그 일기를 지워 내 사진을 지우는 길도 없다
    other = signup(client)
    with SessionLocal() as db:
        db.add(RoomMember(room_id=room_id, user_id=other["user_id"], relation_tag="CHILD"))
        db.commit()
    stolen = _post(client, room_id, photo_id=mine)
    assert stolen.status_code == 404 and stolen.json()["code"] == "PHOTO_NOT_FOUND"


def test_unknown_session_id_is_ignored(client):
    signup(client)
    room_id = make_room(client)["room_id"]
    r = _post(client, room_id, session_id=str(uuid.uuid4()))
    assert r.status_code == 201, r.text


# ---------------------------------------------------------------- 일기 한 건 (GET /diaries/{id}, HOME_002)


def _diary(room_id, author_type="FAMILY", status="POSTED"):
    """일기를 DB 에 직접 넣는다 (test_family_news.py 의 _diary 와 같은 방법)."""
    with SessionLocal() as db:
        diary = Diary(
            room_id=room_id,
            author_type=author_type,
            author_user_id=db.get(FamilyRoom, room_id).owner_user_id if author_type == "FAMILY" else None,
            body="오늘 공원을 걸었어요.",
            mood="GOOD",
            illustration_type="NONE",
            request_id=uuid.uuid4(),
            status=status,
        )
        db.add(diary)
        db.commit()
        return diary.diary_id


def test_get_diary_same_as_list(client):
    signup(client)
    room_id = make_room(client)["room_id"]
    ids = [_diary(room_id), _diary(room_id, "ELDER")]
    listed = {d["diary_id"]: d for d in client.get(f"/api/rooms/{room_id}/diaries").json()["diaries"]}
    for diary_id in ids:
        r = client.get(f"/api/diaries/{diary_id}")
        assert r.status_code == 200, r.text
        assert r.json() == listed[diary_id]


def test_get_diary_hidden(client):
    assert client.get("/api/diaries/1").status_code == 401  # 로그인 전
    signup(client)
    room_id = make_room(client)["room_id"]
    diary_id, deleted = _diary(room_id), _diary(room_id, status="DELETED")
    for hidden in (999999, deleted):
        r = client.get(f"/api/diaries/{hidden}")
        assert r.status_code == 404
        assert r.json()["code"] == "DIARY_NOT_FOUND"
    signup(client)  # 다른 계정으로 로그인
    r = client.get(f"/api/diaries/{diary_id}")
    assert r.status_code == 404
    assert r.json()["code"] == "DIARY_NOT_FOUND"


def test_get_diary_does_not_mark_read(client):
    signup(client)
    room_id = make_room(client)["room_id"]
    diary_id = _diary(room_id, "ELDER")
    assert client.get(f"/api/diaries/{diary_id}").json()["read_by_me"] is False
    listed = client.get(f"/api/rooms/{room_id}/diaries").json()["diaries"]
    assert [d["read_by_me"] for d in listed if d["diary_id"] == diary_id] == [False]


# -------------------------------------------------------- 어르신 '내 일기' (GET /elder/diaries, ELDER_ALBUM_001 ④)


def _mine(client):
    r = client.get("/api/elder/diaries")
    assert r.status_code == 200, r.text
    return [d["diary_id"] for d in r.json()["diaries"]]


def test_elder_diaries_newest_first_and_only_elder(client):
    room_id = setup_elder(client)["room_id"]
    first, second = _diary(room_id, "ELDER"), _diary(room_id, "ELDER")
    family = _diary(room_id)
    _diary(room_id, "ELDER", status="DELETED")
    assert _mine(client) == [second, first]
    listed = [d["diary_id"] for d in client.get(f"/api/rooms/{room_id}/diaries").json()["diaries"]]
    assert set(listed) == {first, second, family}  # 가족 목록은 전과 같이 다 보임


def test_elder_diaries_other_room_hidden(client):
    old_room = setup_elder(client)["room_id"]
    _diary(old_room, "ELDER")
    setup_elder(client)  # 기기 쿠키가 새 가족방 것으로 바뀜
    assert _mine(client) == []


def test_elder_diaries_need_device(client):
    signup(client)
    r = client.get("/api/elder/diaries")
    assert r.status_code == 401
    assert r.json()["code"] == "DEVICE_REQUIRED"


def test_elder_diaries_limit(client, monkeypatch):
    monkeypatch.setattr("app.routers.diaries.ELDER_DIARY_LIST_LIMIT", 2)
    room_id = setup_elder(client)["room_id"]
    ids = [_diary(room_id, "ELDER") for _ in range(3)]
    assert _mine(client) == [ids[2], ids[1]]
