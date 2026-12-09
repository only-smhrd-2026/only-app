-- 12/9 어르신 전화번호 (D142). 가족방 설정에서 방장이 넣으면 위급 카드·가족 홈 [전화하기]가 바로 건다.
-- 여러 번 돌려도 같은 결과가 되게 IF NOT EXISTS.
ALTER TABLE family_rooms ADD COLUMN IF NOT EXISTS elder_phone VARCHAR(11);
