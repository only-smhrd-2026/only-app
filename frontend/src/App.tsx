/**
 * 화면 25개 + 지난 일기(11/13, D60) ↔ 경로 표 (설계안 v1 4절). 파일 이름 = 화면설계서 화면 ID (D11).
 * 아직 없는 화면은 NotYet 이 "준비 중" 을 보여 준다. 화면을 만들면 Screen 칸에 컴포넌트를 넣는다.
 */
import { lazy, Suspense, useEffect, type ComponentType } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import type { DeviceOut } from './api/types'
import { ElderBackFrame } from './components/ElderUi'
import FamilyFrame, { SubFrame } from './components/FamilyFrame'
import { useFetch } from './hooks/useFetch'
import NotYet from './screens/NotYet'
import NotFound from './screens/NotFound'

const ELDER_ALBUM_001 = lazy(() => import('./screens/elder/ELDER_ALBUM_001'))
const ELDER_CHAT_001 = lazy(() => import('./screens/elder/ELDER_CHAT_001'))
const ELDER_CHAT_002 = lazy(() => import('./screens/elder/ELDER_CHAT_002'))
const ELDER_CONNECT_001 = lazy(() => import('./screens/elder/ELDER_CONNECT_001'))
const ELDER_DIARY_001 = lazy(() => import('./screens/elder/ELDER_DIARY_001'))
const ELDER_DIARY_002 = lazy(() => import('./screens/elder/ELDER_DIARY_002'))
const ELDER_DIARY_003 = lazy(() => import('./screens/elder/ELDER_DIARY_003'))
const ELDER_DIARY_004 = lazy(() => import('./screens/elder/ELDER_DIARY_004'))
const ELDER_FAMILY_001 = lazy(() => import('./screens/elder/ELDER_FAMILY_001'))
const ELDER_HOME_001 = lazy(() => import('./screens/elder/ELDER_HOME_001'))
const ELDER_MEMORY_001 = lazy(() => import('./screens/elder/ELDER_MEMORY_001'))
const ELDER_MIND_001 = lazy(() => import('./screens/elder/ELDER_MIND_001'))
const ELDER_MIND_002 = lazy(() => import('./screens/elder/ELDER_MIND_002'))
const ELDER_MOOD_002 = lazy(() => import('./screens/elder/ELDER_MOOD_002'))
const ELDER_RECALL_001 = lazy(() => import('./screens/elder/ELDER_RECALL_001'))
const ELDER_SETTING_001 = lazy(() => import('./screens/elder/ELDER_SETTING_001'))
const ACCOUNT_001 = lazy(() => import('./screens/family/ACCOUNT_001'))
const FDIARY_001 = lazy(() => import('./screens/family/FDIARY_001'))
const GROUP_001 = lazy(() => import('./screens/family/GROUP_001'))
const GROUP_002 = lazy(() => import('./screens/family/GROUP_002'))
const HOME_001 = lazy(() => import('./screens/family/HOME_001'))
const HOME_002 = lazy(() => import('./screens/family/HOME_002'))
const HOME_003 = lazy(() => import('./screens/family/HOME_003'))
const JOIN_001 = lazy(() => import('./screens/family/JOIN_001'))
const LOGIN_001 = lazy(() => import('./screens/family/LOGIN_001'))
const ME_001 = lazy(() => import('./screens/family/ME_001'))
const MEMORY_001 = lazy(() => import('./screens/family/MEMORY_001'))
const NOTI_001 = lazy(() => import('./screens/family/NOTI_001'))
const PHOTO_001 = lazy(() => import('./screens/family/PHOTO_001'))
const POLICY_001 = lazy(() => import('./screens/family/POLICY_001'))
const UPLOAD_001 = lazy(() => import('./screens/family/UPLOAD_001'))
const UPLOAD_002 = lazy(() => import('./screens/family/UPLOAD_002'))
const UPLOAD_003 = lazy(() => import('./screens/family/UPLOAD_003'))
const WEEKLY_001 = lazy(() => import('./screens/family/WEEKLY_001'))

export type ScreenDef = { id: string; path: string; title: string; Screen?: ComponentType }

export const SCREENS: ScreenDef[] = [
  // ---- 어르신 (10 + 지난 일기 + 마음 체크 2)
  { id: 'ELDER_CONNECT_001', path: '/elder/connect', title: '어르신 기기 연결', Screen: ELDER_CONNECT_001 },
  { id: 'ELDER_HOME_001', path: '/elder', title: '어르신 홈', Screen: ELDER_HOME_001 },
  { id: 'ELDER_TODAY_001', path: '/elder/today', title: '오늘의 한 장', Screen: ELDER_HOME_001 },
  { id: 'ELDER_MEMORY_001', path: '/elder/memory/:sessionId', title: '회상 대화', Screen: ELDER_MEMORY_001 },
  // 12/2 오늘 사진 다시 보기 — 회상이 끝난 뒤 [오늘 사진] · 지난 회상(한 주) · 지난 날 이야기
  { id: 'ELDER_RECALL_001', path: '/elder/recall', title: '오늘 나눈 이야기', Screen: ELDER_RECALL_001 },
  { id: 'ELDER_RECALL_002', path: '/elder/recall/past', title: '지난 회상', Screen: ELDER_RECALL_001 },
  { id: 'ELDER_RECALL_003', path: '/elder/recall/:sessionId', title: '지난 회상 보기', Screen: ELDER_RECALL_001 },
  { id: 'ELDER_ALBUM_001', path: '/elder/album', title: '사진첩', Screen: ELDER_ALBUM_001 },
  // 11/25 심심이 잡담 (D106) — 홈의 심심이를 누르면. 지난 이야기 목록·하나 보기는 같은 화면 파일
  { id: 'ELDER_CHAT_001', path: '/elder/chat', title: '심심이랑 이야기', Screen: ELDER_CHAT_001 },
  { id: 'ELDER_CHAT_002', path: '/elder/chat/past', title: '지난 이야기', Screen: ELDER_CHAT_002 },
  { id: 'ELDER_CHAT_003', path: '/elder/chat/past/:sessionId', title: '지난 이야기 보기', Screen: ELDER_CHAT_002 },
  { id: 'ELDER_DIARY_001', path: '/elder/diary', title: '오늘 일기', Screen: ELDER_DIARY_001 },
  { id: 'ELDER_DIARY_002', path: '/elder/diary/:sessionId', title: '일기 대화', Screen: ELDER_DIARY_002 },
  { id: 'ELDER_DIARY_003', path: '/elder/diary/:sessionId/confirm', title: '일기 확인', Screen: ELDER_DIARY_003 },
  { id: 'ELDER_DIARY_004', path: '/elder/diaries', title: '지난 일기', Screen: ELDER_DIARY_004 }, // 11/13 새 화면 (D60)
  { id: 'ELDER_FAMILY_001', path: '/elder/family-news', title: '가족 소식', Screen: ELDER_FAMILY_001 },
  // 11/14 새 화면 2개 — 마음 체크 (D56·D66). 초대는 오늘의 한 장처럼 홈 위에 뜬다
  { id: 'ELDER_MOOD_001', path: '/elder/mood', title: '마음 체크 초대', Screen: ELDER_HOME_001 },
  { id: 'ELDER_MOOD_002', path: '/elder/mood-check', title: '마음 체크', Screen: ELDER_MOOD_002 },
  // 11/23 시안 옮기기 새 화면 3개 — 홈 6칸의 '내 마음'·'설정'
  { id: 'ELDER_MIND_001', path: '/elder/mind', title: '내 마음', Screen: ELDER_MIND_001 },
  { id: 'ELDER_MIND_002', path: '/elder/mind/memory-game', title: '기억력 놀이', Screen: ELDER_MIND_002 },
  { id: 'ELDER_SETTING_001', path: '/elder/settings', title: '어르신 설정', Screen: ELDER_SETTING_001 },
  // ---- 가족 (15)
  { id: 'LOGIN_001', path: '/login', title: '로그인', Screen: LOGIN_001 },
  { id: 'JOIN_001', path: '/join', title: '가족방 참여', Screen: JOIN_001 },
  { id: 'GROUP_001', path: '/groups/new', title: '가족방 만들기', Screen: GROUP_001 },
  { id: 'GROUP_002', path: '/groups/:roomId/members', title: '구성원', Screen: GROUP_002 },
  { id: 'HOME_001', path: '/', title: '가족 홈', Screen: HOME_001 },
  { id: 'HOME_002', path: '/diaries/:diaryId', title: '일기 상세', Screen: HOME_002 },
  { id: 'HOME_003', path: '/calendar/:roomId', title: '일기 달력', Screen: HOME_003 }, // 11/25 ?day=YYYY-MM-DD 면 그날 일기
  // 11/23 사진첩 탭 — 올리기 두 갈래 + 분류 칩 + 달별 사진. 옛 '올린 사진'(GROUP_004)을 합침
  { id: 'PHOTO_001', path: '/photos', title: '사진첩', Screen: PHOTO_001 },
  { id: 'UPLOAD_001', path: '/upload', title: '사진 올리기', Screen: UPLOAD_001 },
  { id: 'UPLOAD_002', path: '/upload/target', title: '올릴 가족방 고르기', Screen: UPLOAD_002 },
  { id: 'UPLOAD_003', path: '/upload/result', title: '올린 결과', Screen: UPLOAD_003 },
  { id: 'FDIARY_001', path: '/fdiary', title: '내 일기 보내기', Screen: FDIARY_001 }, // 11/23 3단계 → 한 화면, 사진첩 탭의 하위 화면
  { id: 'WEEKLY_001', path: '/weekly/:roomId', title: '주간 이야기', Screen: WEEKLY_001 },
  { id: 'NOTI_001', path: '/notifications', title: '알림', Screen: NOTI_001 },
  { id: 'ACCOUNT_001', path: '/account/withdraw', title: '회원 탈퇴', Screen: ACCOUNT_001 }, // 11/19 새 화면
  { id: 'ME_001', path: '/me', title: '내 정보', Screen: ME_001 }, // 11/27 가족방 탭 '내 정보' 칸
  { id: 'MEMORY_001', path: '/memories/:sessionId', title: '회상', Screen: MEMORY_001 }, // 11/27 회상 상세·댓글
  // 11/17 새 화면 — 로그인 전에도 열려야 해서 TAB·SUB 어디에도 넣지 않는다(틀 밖, 화면이 스스로 ← 를 그린다)
  { id: 'POLICY_001', path: '/policy', title: '약관·개인정보 처리방침', Screen: POLICY_001 },
]

/**
 * 홈 화면 아이콘으로 열 때의 첫 주소 (manifest start_url, D68). 어르신 폰이면 어르신 홈, 아니면 가족 홈
 * (가족 홈은 로그인 안 했으면 로그인으로 보낸다). 한 폰이 둘 다면(개발용 폰) 어르신이 먼저다.
 * 401 이 아닌 실패(폰을 켠 직후 망이 아직 안 붙음 등)는 붙을 때까지 다시 묻는다 — 어르신 폰이 가족 화면으로 가지 않게.
 */
function Start() {
  const { data, error, reload } = useFetch<DeviceOut>('/api/devices/me')
  const notElder = error?.status === 401
  useEffect(() => {
    if (!error || notElder) return
    const timer = window.setTimeout(reload, 5_000) // 어르신 홈(ELDER_HOME_001)과 같은 간격
    return () => window.clearTimeout(timer)
  }, [error, notElder, reload])
  if (data) return <Navigate to="/elder" replace />
  if (notElder) return <Navigate to="/" replace />
  if (error)
    return (
      <main className="elder">
        <p className="elder-text">연결이 잠깐 끊겼어요. 잠시 뒤에 다시 열어 볼게요.</p>
      </main>
    )
  return null
}

// 가족 탭 첫 화면 4개(11/23 시안: 홈·사진첩·주간 이야기·가족방)는 공통 틀(위 막대·아래 탭, D70) 안에 들어간다
const TAB_SCREENS = new Set(['HOME_001', 'PHOTO_001', 'WEEKLY_001', 'GROUP_002'])
// 그 밖의 가족 화면은 위 ← 만 있는 하위 화면 틀(D70). 로그인·참여는 틀 없이(목업 '설계서대로')
// 위 [← 뒤로]가 없는 어르신 화면 — 홈(오늘의 한 장·마음 체크 초대도 홈 화면)과 기기 연결. 나머지 어르신 화면은 ElderBackFrame (D97)
const ELDER_NO_BACK = new Set(['ELDER_HOME_001', 'ELDER_TODAY_001', 'ELDER_MOOD_001', 'ELDER_CONNECT_001'])
const isElderBacked = (s: { id: string }) => s.id.startsWith('ELDER_') && !ELDER_NO_BACK.has(s.id)
const SUB_SCREENS = new Set(['GROUP_001', 'HOME_002', 'HOME_003', 'UPLOAD_001', 'UPLOAD_002', 'UPLOAD_003', 'FDIARY_001', 'NOTI_001', 'ACCOUNT_001', 'ME_001', 'MEMORY_001'])
const route = ({ id, path, title, Screen }: ScreenDef) => (
  <Route key={id} path={path} element={Screen ? <Screen /> : <NotYet id={id} title={title} />} />
)

export default function App() {
  return (
    <Suspense fallback={null}>
      <Routes>
        <Route element={<FamilyFrame />}>{SCREENS.filter((s) => TAB_SCREENS.has(s.id)).map(route)}</Route>
        <Route element={<SubFrame />}>{SCREENS.filter((s) => SUB_SCREENS.has(s.id)).map(route)}</Route>
        <Route element={<ElderBackFrame />}>{SCREENS.filter(isElderBacked).map(route)}</Route>
        {SCREENS.filter((s) => !TAB_SCREENS.has(s.id) && !SUB_SCREENS.has(s.id) && !isElderBacked(s)).map(route)}
        <Route path="/start" element={<Start />} />
        {/* 11/23 옛 주소 — 올린 사진·가족 일기 쓰기·확인은 사진첩·오늘 소식으로 합쳐짐 */}
        <Route path="/groups/:roomId/photos" element={<Navigate to="/photos" replace />} />
        <Route path="/fdiary/*" element={<Navigate to="/fdiary" replace />} />
        {/* 12/14 회상 마무리(ELDER_MEMORY_002)는 만들지 않음 — 마무리는 대화 화면 안, 다시 보기는 오늘 나눈 이야기 */}
        <Route path="/elder/memory/:sessionId/done" element={<Navigate to="/elder/recall" replace />} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </Suspense>
  )
}
