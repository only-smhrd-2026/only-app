-- 12/2 주간 이야기 가족 소식 AI 한 줄·주제 (D129). 가족 일기를 올리면 서버가 채운다. 예전 일기는 NULL(첫 문장으로 보임).
-- 여러 번 돌려도 같은 결과가 되게 IF NOT EXISTS.
ALTER TABLE diaries ADD COLUMN IF NOT EXISTS news_line VARCHAR(40);
ALTER TABLE diaries ADD COLUMN IF NOT EXISTS news_topic VARCHAR(10);
