-- 12/3 기억력 놀이 적응형 추천·난이도 (D139): 놀이 종류·난이도 칸 + 같은 날 다른 놀이도 따로 1줄.
-- 여러 번 돌려도 같은 결과가 되게 IF NOT EXISTS / DROP IF EXISTS.
ALTER TABLE mood_checks ADD COLUMN IF NOT EXISTS game VARCHAR(8) CHECK (game IN ('WORDS', 'PAIRS', 'MISSING', 'ORDER'));
ALTER TABLE mood_checks ADD COLUMN IF NOT EXISTS game_level SMALLINT CHECK (game_level BETWEEN 1 AND 3);
ALTER TABLE mood_checks DROP CONSTRAINT IF EXISTS uq_mood_checks_room_id_check_date_kind;
ALTER TABLE mood_checks DROP CONSTRAINT IF EXISTS uq_mood_checks_room_id_check_date_kind_game;
ALTER TABLE mood_checks ADD CONSTRAINT uq_mood_checks_room_id_check_date_kind_game
    UNIQUE NULLS NOT DISTINCT (room_id, check_date, kind, game);
