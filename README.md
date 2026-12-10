# 하루한장

가족이 올린 사진 한 장을 보며 어르신이 AI 캐릭터 꼬마심심이와 말로 이야기를 나누는 앱이에요.
나눈 이야기는 짧은 일기가 되어 가족에게 전해져요.

스마트인재개발원 2026 기업연계 실전프로젝트에서 팀 **ONLy:** 가 심심이(주)와 함께 만들었어요.

<p align="center">
  <img src="docs/screenshots/elder-home.png" width="200" alt="어르신 홈: 오늘 사진, 일기 쓰기, 가족 소식, 사진첩, 내 마음, 수다 떨기 여섯 칸">
  <img src="docs/screenshots/elder-recall.png" width="200" alt="회상 대화: 사진 아래에 심심이의 질문과 말하기 버튼">
  <img src="docs/screenshots/elder-diary.png" width="200" alt="그림일기: AI가 그린 그림, 일기 세 문장, 오늘 기분">
  <img src="docs/screenshots/family-home.png" width="200" alt="가족 홈: 오늘 이야기한 시각, 요일별 기분, 전화 버튼">
</p>
<p align="center"><sub>왼쪽부터 어르신 홈 · 사진 보며 이야기 · 그림일기 · 가족 홈 (대화 화면 속 사진은 흐리게 가렸어요)</sub></p>

## 왜 만들었나

혼자 지내시는 어르신은 하루에 말 한마디 나눌 사람이 없는 날이 많아요. 떨어져 사는 가족은 안부가 궁금해도 매일 전화하기가 쉽지 않고 전화를 해도 "별일 없다"는 대답만 듣고 끊게 되죠.

그래서 사진을 가운데에 두었어요. 가족은 사진만 올려 두면 되고 어르신은 그 사진을 보며 옛날이야기를 꺼내요. 이야기가 끝나면 어르신이 [네, 보내요]를 눌러 가족에게 일기로 보내요. 가족은 그걸 읽고 다음 통화에서 꺼낼 이야깃거리를 얻어요.

## 어떻게 쓰나

| | 어르신 | 가족 |
|---|---|---|
| 기기 | 폰 하나. 가족이 보낸 링크를 한 번 누르면 연결돼요. 가입도 비밀번호도 없어요. | 폰이나 PC 브라우저. 이메일이나 카카오로 가입해요. |
| 하는 일 | 글 대신 말로 대답해요. 화면에는 큰 버튼 몇 개만 있어요. | 사진을 올리고, 어르신이 보낸 일기와 한 주 이야기를 받아 봐요. |

설치 파일 없이 브라우저에서 열리고 홈 화면에 추가하면 앱처럼 쓸 수 있어요(PWA).

## 주요 기능

**어르신**

- **오늘 사진**: 매일 가족 사진 한 장을 골라 보여 줘요. 심심이가 사진에 대해 몇 가지를 묻고 사이사이 가벼운 기억력 문제도 섞어요.
- **일기 쓰기**: 오늘 있었던 일을 몇 마디 말하면 심심이가 세 문장 정도로 정리해요. 사진이 없는 날은 이야기에 나온 물건을 AI가 그림으로 그려 줘요.
- **가족 소식 · 사진첩**: 가족이 올린 사진과 글을 크게 보고 소리로 들어요. 가족이 녹음해 보낸 목소리 답장도 여기서 들어요.
- **내 마음**: 짧은 기분 질문에 답하면 심심이가 이번 주 모습을 정리해 줘요.
- **수다 떨기**: 홈의 심심이를 누르면 주제 없이 이야기를 나눠요.

**가족**

- **가족 홈**: 어르신이 오늘 몇 시에 이야기하셨는지, 요일별 기분이 어땠는지 한눈에 보여요. 바로 전화를 걸 수 있는 버튼도 있어요.
- **주간 이야기**: 한 주 동안 나눈 이야기를 편지처럼 묶어 보여 줘요. 평소와 달라 보이는 점이 있으면 무엇을 해 보면 좋을지도 알려 줘요.
- **여쭤보기**: 어르신께 여쭤볼 질문을 골라 두면 심심이가 다음 대화에서 대신 묻고 어르신 답을 가족에게 전해 줘요.
- **위험 신호 알림**: 대화 중에 위험한 말이 나오면 AI에 맡기기 전에 정해 둔 규칙으로 먼저 걸러 가족에게 바로 알려요.

## 기술 구성

```mermaid
flowchart LR
  E["어르신 폰<br/>(PWA)"] -- 녹음 --> API
  F["가족 폰·PC<br/>(PWA)"] --> API
  API["FastAPI 서버"] --> DB[("PostgreSQL")]
  API --> R2["사진 보관<br/>Cloudflare R2"]
  API --> STT["리턴제로<br/>음성 → 글"]
  API --> LLM["Claude<br/>대화·일기"]
  API --> TTS["Google TTS<br/>글 → 음성"]
  API --> IMG["Workers AI<br/>그림일기"]
```

| 영역 | 사용한 것 |
|---|---|
| 화면 | React 19, TypeScript, Vite (PWA, 웹 푸시) |
| 서버 | Python 3.12, FastAPI, SQLAlchemy, APScheduler |
| DB · 저장소 | PostgreSQL 16, Cloudflare R2 |
| AI | Claude Haiku(대화·일기·요약), 리턴제로 스트리밍 STT, Google Cloud TTS, Workers AI FLUX.2(그림) |
| 배포 | Docker Compose, Caddy(HTTPS 자동 발급), AWS EC2 |

만들면서 지킨 원칙이 몇 가지 있어요.

- 어르신이 하신 말은 AI에게 지시문이 아닌 데이터로만 넘겨요. AI가 만든 답은 서버가 금지어, 길이, 질문 개수를 한 번 더 확인한 뒤에 내보내요.
- 서버 로그에는 어르신과 가족이 한 말, 사진 설명을 남기지 않아요.
- 무언가를 정할 때마다 이유와 대안을 [docs/DECISIONS.md](docs/DECISIONS.md)에 번호를 붙여 적었어요.

## 내 PC에서 실행하기

API 키가 없어도 돌아가요. `.env`를 비워 두면 AI, 음성, 그림이 모두 미리 정해 둔 가짜 응답으로 동작해요.

준비물: Docker Desktop, Python 3.12와 [uv](https://docs.astral.sh/uv/), Node 20 이상

```bash
git clone https://github.com/only-smhrd-2026/only-app.git
cd only-app
cp .env.example .env          # Windows PowerShell: Copy-Item .env.example .env

docker compose up -d db       # DB
cd backend
uv sync
uv run python -m scripts.seed # 테이블과 시험용 데이터
uv run uvicorn app.main:app --reload
```

터미널을 하나 더 열어서:

```bash
cd frontend
npm install
npm run dev
```

`http://localhost:5173`에서 `test@haru.local` / `test1234`로 로그인하면 가족 화면이 열려요.
어르신 화면 연결 링크, 폰에서 여는 방법, 자주 막히는 문제는 [팀 협업 가이드](docs/CONTRIBUTING.md#10분-안에-실행)에 있어요.

## 폴더

```
frontend/   화면 (어르신 화면과 가족 화면이 한 앱에 있어요)
backend/    서버, AI 연결, 테스트
db/         테이블 정의(schema.sql), 시험용 데이터, 배포 서버용 변경 SQL
data/       기억력 문제, 사진 분류 목록, 금지어
deploy/     배포 스크립트
docs/       구조 설명, 결정 기록, 협업 가이드
```

구조와 요청 흐름은 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)에 자세히 적어 두었어요.

## 팀 ONLy:

| 이름 | 맡은 일 | GitHub |
|---|---|---|
| 박유승 | 팀장. 사진 올리기·가족방·일기 API와 화면, 기획, 사용자 검증 | [@starjr125](https://github.com/starjr125) |
| 홍진성 | 개발 총괄. AI 대화·음성·사진 분류, 배포, 코드 리뷰 | [@hongjinkong](https://github.com/hongjinkong) |
| 김승희 | 화면. 어르신 화면 전체와 가족 화면, 실기기 확인 | [@jjudahui933-art](https://github.com/jjudahui933-art) |
| 천주웅 | DB. 테이블 설계, 예약 작업, 사진첩·알림·주간 API | [@rudmeon](https://github.com/rudmeon) |

브랜치를 어떻게 나누고 PR을 어떻게 합쳤는지는 [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md)에 있어요.

꼬마심심이 캐릭터의 권리는 심심이(주)에 있어요.
