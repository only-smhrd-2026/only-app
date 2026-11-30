-- 11/30 주간 이야기 A안 (D123): 주간 AI 가 만든 결론 한 줄·요약·낱말·여쭐 질문 + 심심이가 여쭤보기.
-- 여러 번 돌려도 같은 결과가 되게 IF NOT EXISTS 로 만든다.
ALTER TABLE weekly_summaries ADD COLUMN IF NOT EXISTS report JSONB;

CREATE TABLE IF NOT EXISTS family_asks (
    ask_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    room_id BIGINT NOT NULL REFERENCES family_rooms(room_id),
    user_id BIGINT NOT NULL REFERENCES users(user_id),
    question VARCHAR(60) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    session_id UUID REFERENCES sessions(session_id),
    answer VARCHAR(120),
    answered_at TIMESTAMPTZ
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_family_asks_room_waiting ON family_asks(room_id) WHERE session_id IS NULL;

-- 여쭤보기 답 알림 종류 (schema.sql notifications.kind 와 같은 목록)
ALTER TABLE notifications DROP CONSTRAINT IF EXISTS notifications_kind_check;
ALTER TABLE notifications ADD CONSTRAINT notifications_kind_check CHECK (kind IN (
    'MEMORY_REMINDER', 'DIARY_REMINDER', 'DIARY_POSTED', 'WEEKLY_READY', 'DEVICE_CONNECTED',
    'NO_RECORD_2D', 'PERMISSION_OFF',
    'SESSION_ERROR_3X', 'TTS_ERROR', 'PICK_SKIPPED_2X',
    'MOOD_URGENT', 'MOOD_LOW_2D',
    'ELDER_REPLY', 'URGENT_MISSED',
    'ASK_ANSWERED'));
