"""비밀번호 해시(bcrypt), 가족 세션 JWT, 토큰 해시, 쿠키, 속도 제한(로그인·음성 인식·가족 일기 동무·연동 키), 하루 상한.

D2, D20, D46, D58.
"""

from __future__ import annotations

import hashlib
import secrets
import time
from collections import Counter, OrderedDict, defaultdict, deque
from datetime import date
from threading import Lock
from time import monotonic

import bcrypt
import jwt
from fastapi import Response

from app.config import (
    DEVICE_COOKIE_DAYS,
    FAMILY_AI_RATE_PER_MIN,
    LOGIN_FAIL_PER_EMAIL,
    LOGIN_FAIL_WINDOW_SEC,
    LOGIN_RATE_PER_MIN,
    SESSION_COOKIE_DAYS,
    SPEECH_RATE_PER_MIN,
    STT_RATE_PER_MIN,
    now_kst,
    settings,
    today_kst,
)

SESSION_COOKIE = "session"  # 가족 (JWT)
DEVICE_COOKIE = "device"  # 어르신 기기 (토큰 원문; 서버는 SHA-256 해시만 저장)


def hash_password(password: str) -> str:
    # rounds 10: 동기 엔드포인트 CPU 점유 완화 (D3)
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=10)).decode()


# 계정이 없을 때도 같은 시간이 걸리게 비교할 가짜 해시(rounds 10 — hash_password 와 같음). 어떤 비밀번호와도 안 맞는다
_DUMMY_HASH = b"$2b$10$1wUmGUypDP/Y5i9CgKOYmuqy/P/FW3b3KMyFS0KZgV0G0kFIndwqe"


def verify_password(password: str, password_hash: str | None) -> bool:
    # bcrypt 5 는 72바이트 초과 입력에 ValueError → 500 대신 로그인 실패로
    if len(password.encode()) > 72:
        return False
    if not password_hash:  # 없는 계정도 bcrypt 를 한 번 — 걸린 시간으로 가입 여부가 드러나지 않게 (D20, 11/18 다듬기)
        bcrypt.checkpw(password.encode(), _DUMMY_HASH)
        return False
    return bcrypt.checkpw(password.encode(), password_hash.encode())


def create_session_jwt(user_id: int) -> str:
    now = int(now_kst().timestamp())
    payload = {"sub": str(user_id), "iat": now, "exp": now + SESSION_COOKIE_DAYS * 86400}
    return jwt.encode(payload, settings.JWT_SECRET, algorithm="HS256")


def decode_session_jwt(token: str) -> int | None:
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=["HS256"])  # alg 고정
        return int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


def new_token() -> str:
    return secrets.token_urlsafe(32)


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def set_cookie(response: Response, name: str, value: str, days: int) -> None:
    # Secure 는 dev 에서만 끔 (Safari 가 localhost 의 Secure 쿠키를 거부). 배포는 항상 켬.
    response.set_cookie(
        name,
        value,
        max_age=days * 86400,
        httponly=True,
        secure=not settings.is_dev,
        samesite="lax",
        path="/",
    )


def set_session_cookie(response: Response, user_id: int) -> None:
    set_cookie(response, SESSION_COOKIE, create_session_jwt(user_id), SESSION_COOKIE_DAYS)


def set_device_cookie(response: Response, raw_token: str) -> None:
    set_cookie(response, DEVICE_COOKIE, raw_token, DEVICE_COOKIE_DAYS)


def clear_cookie(response: Response, name: str) -> None:
    response.delete_cookie(name, path="/", httponly=True, secure=not settings.is_dev, samesite="lax")


# ponytail: 프로세스 메모리 카운터 (uvicorn --workers 1 전제, D9). 재시작하면 초기화되지만 무방 (D20).
_login_hits: dict[str, deque[float]] = defaultdict(deque)
_signup_hits: dict[str, deque[float]] = defaultdict(deque)
_account_failures: OrderedDict[str, deque[float]] = OrderedDict()
_account_failure_lock = Lock()
_stt_hits: dict[str, deque[float]] = defaultdict(deque)
_invite_hits: dict[str, deque[float]] = defaultdict(deque)
_family_ai_hits: dict[int, deque[float]] = defaultdict(deque)
_speech_hits: dict[int, deque[float]] = defaultdict(deque)


def _allowed(hits: deque[float], per_min: int) -> bool:
    now = time.monotonic()
    while hits and now - hits[0] > 60:
        hits.popleft()
    if len(hits) >= per_min:
        return False
    hits.append(now)
    return True


def login_allowed(ip: str) -> bool:
    return _allowed(_login_hits[ip], LOGIN_RATE_PER_MIN)


def signup_allowed(ip: str) -> bool:
    """가입은 같은 IP 에서 분당 상한까지만(로그인 시도 칸과 따로 센다) — 계정을 찍어 내지 못하게 (11/19)."""
    return _allowed(_signup_hits[ip], LOGIN_RATE_PER_MIN)


def _expire_account_failures(now: float) -> None:
    cutoff = now - LOGIN_FAIL_WINDOW_SEC
    while _account_failures and next(iter(_account_failures.values()))[-1] <= cutoff:
        _account_failures.popitem(last=False)


def reserve_login_attempt(email: str) -> bool:
    """비밀번호를 비교하기 전에 이 이메일의 시도 칸을 하나 잡는다. 이미 상한이면 잡지 않고 False(막힘).

    '막혔는지 확인'과 '기록'이 한 잠금 안이라, 같은 이메일로 동시에 온 요청도 상한까지만 비교에 들어간다
    (둘을 따로 하면 느린 bcrypt 비교 동안 전부 확인을 통과한다). 비교가 맞으면 부른 쪽이 clear_login_failures 로
    지우고, 틀리면 잡은 칸이 그대로 실패 1번으로 남는다.
    """
    email = email.lower()
    with _account_failure_lock:
        now = monotonic()
        _expire_account_failures(now)
        failures = _account_failures.setdefault(email, deque())
        if len(failures) >= LOGIN_FAIL_PER_EMAIL:
            return False
        while failures and now - failures[0] >= LOGIN_FAIL_WINDOW_SEC:
            failures.popleft()
        failures.append(now)
        _account_failures.move_to_end(email)
        return True


def clear_login_failures(email: str) -> None:
    with _account_failure_lock:
        _account_failures.pop(email.lower(), None)


def reserve_integration_attempt(ip: str) -> bool:
    """꼬마심심이 연동 키 맞히기 막기. 같은 IP 의 시도를 로그인과 같은 표·같은 상한
    (LOGIN_FAIL_PER_EMAIL 번 / LOGIN_FAIL_WINDOW_SEC 초)·같은 방식(비교 전에 칸을 먼저 잡기)으로 센다.
    이름표에 '@' 가 없어 이메일과 겹치지 않는다. 키가 맞으면 부른 쪽이 clear_integration_attempts 로 지운다."""
    return reserve_login_attempt(f"integration:{ip}")


def clear_integration_attempts(ip: str) -> None:
    clear_login_failures(f"integration:{ip}")


def stt_allowed(ip: str) -> bool:
    """음성 인식은 부를 때마다 돈이 든다(리턴제로는 연결마다 최소 10초 과금). 같은 IP 에서 분당 상한까지만 (D46)."""
    return _allowed(_stt_hits[ip], STT_RATE_PER_MIN)


def invite_allowed(ip: str) -> bool:
    """초대 상태 조회·기기 연결에 대한 IP 분당 상한 — 무작위 토큰 대입 및 DB 부하 방어."""
    return _allowed(_invite_hits[ip], 20)


def family_ai_allowed(user_id: int) -> bool:
    """가족 일기 동무(Claude)는 가입한 누구나 부를 수 있다. 한 사람이 서버 전체 하루 상한(D46 ⑨)을 다 써서
    어르신 대화가 고정 문장으로 바뀌지 않게, 같은 사람은 분당 상한까지만 (D58)."""
    return _allowed(_family_ai_hits[user_id], FAMILY_AI_RATE_PER_MIN)


def speech_allowed(room_id: int) -> bool:
    """어르신 화면 읽어 주기(Google TTS, D78)는 서버 전체 하루 상한(TTS_PER_DAY)을 대화와 같이 쓴다.
    한 가족방이 그 몫을 다 써서 다른 방 대화가 기기 목소리로 바뀌지 않게, 같은 방은 분당 상한까지만."""
    return _allowed(_speech_hits[room_id], SPEECH_RATE_PER_MIN)


# ponytail: 서버 전체 하루 횟수도 프로세스 메모리 (워커 1개 D9). 날짜가 키라 한국 자정에 저절로 0.
# 재시작하면 0 부터(그날 재시작 수만큼 더 샐 수 있음), 지난 날 키가 하루 3개씩 남는다. 넘치면 DB 로.
_daily_hits: Counter[tuple[str, date]] = Counter()


def daily_allowed(kind: str, cap: int) -> bool:
    """유료 외부 호출(stt·tts·llm) 서버 전체 하루 상한 (D46). 같은 IP 분당 상한과 별개. 허용하면 1 센다."""
    key = (kind, today_kst())
    if _daily_hits[key] >= cap:
        return False
    _daily_hits[key] += 1
    return True


def daily_left(kind: str, cap: int) -> int:
    """오늘 남은 횟수 — 심심이에게 묻기의 '오늘 N번 남았어요' (D134). 사람마다 kind 를 달리 준다."""
    return max(cap - _daily_hits[(kind, today_kst())], 0)
