/**
 * ELDER_RECALL_001~003 — 오늘 나눈 이야기 · 지난 회상 (12/2 사용자 '오늘 사진은 하루 한 번 하고 끝이 아니라').
 * /elder/recall           (001) 홈 [오늘 사진]을 회상이 끝난 뒤 누르면: 사진 + 오늘 이야기 요약(누르면 다시 읽음)
 *                               + [더 이야기하기] [수정하기] — 같은 대화를 다시 연다(POST …/more, 수정하기는 { fix: true })
 *                               + [지난 회상 보기]
 * /elder/recall/past      (002) 지난 회상 한 주(월~일, components/ElderWeek) — 날을 누르면 그날 이야기
 * /elder/recall/:id       (003) 지난 날 이야기 — 사진 + 요약 + [이 사진으로 더 이야기하기] (지난 날은 고치기 없음)
 * 요약은 가족 회상 카드와 같은 글(sessions.family_summary). 다시 연 대화가 끝나면 서버가 몇 분 안에 다시 만든다.
 * 하루에 다시 여는 수는 서버가 막고 그 까닭을 돌려준다 — 화면은 그 문장을 읽어 드린다.
 */
import { useEffect, useState, type ReactNode } from 'react'
import { Navigate, useLocation, useNavigate, useParams } from 'react-router-dom'
import { api, ApiError } from '../../api/client'
import type { RecallOut, RecallWeekOut, SessionGetOut, SessionOut } from '../../api/types'
import { kstDay } from '../../components/ElderCalendar'
import ElderPhoto from '../../components/ElderPhoto'
import { Bub, ElderStop } from '../../components/ElderUi'
import ElderWeek, { weekName } from '../../components/ElderWeek'
import { useLive, type ElderNavState } from '../../hooks/useElderSession'
import { useFetch } from '../../hooks/useFetch'
import { speak, stopSpeaking } from '../../lib/audio'
import './ELDER_RECALL_001.css'

type RecallState = ElderNavState & { item?: RecallOut }

const PLAIN = '이 사진을 보며 이야기를 나누셨어요.' // 가족에게 안 보이는 대화('') — memory_card.PLAIN 과 같은 말
const MAKING = '나눈 이야기를 정리하고 있어요. 조금 뒤에 다시 보여 드릴게요.' // 오늘 대화 요약을 아직 만드는 중(null)
const today = () => kstDay(new Date().toISOString())
// 지난 날 null = 요약이 생기기 전(11/27 회상 카드 전)·AI 장애로 못 만든 대화 — 기다려도 안 생겨서 기본 문장
const lineOf = (r: RecallOut) => r.summary || (r.summary === null && r.date === today() ? MAKING : PLAIN)
const dayName = (date: string) =>
  new Date(`${date}T12:00:00+09:00`).toLocaleDateString('ko-KR', { timeZone: 'Asia/Seoul', month: 'long', day: 'numeric', weekday: 'long' })

export default function ELDER_RECALL_001() {
  const { sessionId } = useParams()
  const { pathname } = useLocation()
  if (pathname === '/elder/recall/past') return <Past />
  return sessionId ? <Day /> : <Today />
}

function Wait() {
  return (
    <main className="elder elder--fit elder-center">
      <p className="elder-text" role="status">잠시만요…</p>
    </main>
  )
}

/** 001 — 오늘 나눈 이야기 */
function Today() {
  const nav = useNavigate()
  const { home } = (useLocation().state ?? {}) as RecallState
  const { data, error, loading, reload } = useFetch<RecallWeekOut>('/api/elder/recalls')
  if (loading) return <Wait />
  if (error || !data) return <main className="elder elder--fit elder-center"><ElderStop text={error?.message} onRetry={reload} /></main>
  const item = data.recalls.find((r) => r.date === today())
  if (!item) // 오늘 한 장을 건너뛰었거나, 대화가 위급으로 끝남 — 지난 회상은 볼 수 있다
    return (
      <Story title="오늘 나눈 이야기" line="오늘 이야기는 다 나눴어요." speed={Number(home?.settings.tts_speed) || 0.9}>
        <button type="button" className="elder-btn" onClick={() => nav('/elder/recall/past', { state: { home } })}>지난 회상 보기</button>
      </Story>
    )
  return <Talkable item={item} title="오늘 나눈 이야기" back="/elder/recall" />
}

/** 003 — 지난 날 이야기. 새로고침으로 넘겨받은 것이 없으면 지난 회상 달력으로 */
function Day() {
  const { item } = (useLocation().state ?? {}) as RecallState
  if (!item) return <Navigate replace to="/elder/recall/past" />
  return <Talkable item={item} title={dayName(item.date)} back="/elder/recall/past" />
}

/** 사진 + 요약 + 다시 열기 버튼 (오늘: 더 이야기하기·수정하기·지난 회상 보기 / 지난 날: 이 사진으로 더 이야기하기) */
function Talkable({ item, title, back }: { item: RecallOut; title: string; back: string }) {
  const nav = useNavigate()
  const live = useLive()
  const { home } = (useLocation().state ?? {}) as RecallState
  const speed = Number(home?.settings.tts_speed) || 0.9
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<string>()

  async function reopen(fix: boolean) {
    if (busy) return
    setBusy(true)
    setNote(undefined)
    try {
      const to = `/elder/memory/${item.session_id}`
      const open = await api<SessionGetOut>(`/api/elder/sessions/${item.session_id}`)
      if (!live.current) return
      // 다시 연 대화에서 [뒤로]로 나왔다 오면 아직 하는 중 — 새로 열지 않고 하던 데서 이어서 (대화 화면이 지난 말을 다시 읽는다)
      if (open.state === 'CONTINUE') return nav(to, { state: { photoUrl: item.photo_url, home, back } })
      const s = await api<SessionOut>(`/api/elder/sessions/${item.session_id}/more`, { body: { fix } })
      // 앞 대화를 말풍선으로 보여 드리게 지난 말도 읽어 넘긴다 (대화 화면의 [더 이야기할래요]와 같다)
      const got = await api<SessionGetOut>(`/api/elder/sessions/${item.session_id}`).catch(() => undefined)
      if (!live.current) return
      const state: ElderNavState = { session: s, photoUrl: item.photo_url, home, turns: got?.turns, back }
      nav(to, { state }) // 대화 중 [뒤로]를 누르면 이 화면으로 (12/2 사용자 — replace 로 열면 홈으로 갔다)
    } catch (e) {
      if (!live.current) return
      setBusy(false)
      const text = e instanceof ApiError ? e.message : '연결이 잠깐 끊겼어요. 다시 눌러 주세요.'
      setNote(text)
      void speak(text, speed)
    }
  }

  return (
    <Story title={title} line={lineOf(item)} speed={speed} photo={item.photo_url} note={note}>
      {item.can_fix ? (
        <>
          <div className="elder-row">
            <button type="button" className="elder-btn" disabled={busy} onClick={() => void reopen(false)}>더 이야기하기</button>
            <button type="button" className="elder-btn elder-btn--secondary" disabled={busy} onClick={() => void reopen(true)}>수정하기</button>
          </div>
          <button type="button" className="elder-btn elder-btn--secondary elder-btn--sm erecall-past" onClick={() => nav('/elder/recall/past', { state: { home } })}>
            지난 회상 보기
          </button>
        </>
      ) : (
        <button type="button" className="elder-btn" disabled={busy} onClick={() => void reopen(false)}>이 사진으로 더 이야기하기</button>
      )}
    </Story>
  )
}

/** 한 화면 틀 — 제목 · 사진 · 심심이 말(들어오면 읽고, 누르면 다시) · 아래 버튼 */
function Story({ title, line, speed, photo, note, children }: { title: string; line: string; speed: number; photo?: string; note?: string; children: ReactNode }) {
  useEffect(() => {
    void speak(`${title}. ${line}`, speed)
    return () => stopSpeaking()
  }, [title, line, speed])
  return (
    <main className="elder elder--fit erecall">
      <h1>{title}</h1>
      {photo ? <ElderPhoto src={photo} alt="그날 사진" /> : <div className="elder-grow" />}
      <Bub text={line} speed={speed} className="elder-bub--long erecall-line" />
      {note && <p className="elder-sub" role="status">{note}</p>}
      {children}
    </main>
  )
}

/** 002 — 지난 회상 한 주 */
function Past() {
  const nav = useNavigate()
  // 고른 주는 이 화면의 기록(state)에 둔다 — 날을 눌러 보고 [뒤로] 오면 이번 주가 아니라 보던 주로 (12/4 사용자)
  const { home, week } = (useLocation().state ?? {}) as RecallState & { week?: string } // 그 주 월요일. 없으면 이번 주
  const speed = Number(home?.settings.tts_speed) || 0.9
  const setWeek = (to: string) => nav('/elder/recall/past', { replace: true, state: { home, week: to } })
  const { data, error, reload } = useFetch<RecallWeekOut>(`/api/elder/recalls${week ? `?week=${week}` : ''}`)
  const shown = data && (!week || data.week === week) ? data : undefined // 주를 바꾸는 사이 옛 주는 쓰지 않는다
  const guide = shown && (shown.recalls.length || shown.prev_week)
    ? `${weekName(shown.week)} 회상이에요. 사진이 있는 날을 누르면 읽어 드려요.`
    : '아직 지난 회상이 없어요.'

  useEffect(() => {
    if (shown) void speak(guide, speed)
    return () => stopSpeaking()
  }, [shown, guide, speed])

  function open(date: string) {
    const item = shown?.recalls.find((r) => r.date === date)
    if (!item) return
    if (date === today()) return nav('/elder/recall', { state: { home } }) // 오늘 것은 고치기도 되는 001 로
    nav(`/elder/recall/${item.session_id}`, { state: { home, item } })
  }

  if (error) return <main className="elder elder--fit elder-center"><ElderStop text={error.message} onRetry={reload} /></main>
  if (!shown) return <Wait />
  return (
    <main className="elder elder--fit erecall-week">
      <ElderWeek
        title="지난 회상"
        noun="회상"
        week={shown.week}
        days={shown.recalls.map((r) => ({ date: r.date, pic: r.photo_url, count: 1 }))}
        prev={shown.prev_week}
        next={shown.next_week}
        onOpen={open}
        onWeek={setWeek}
      />
    </main>
  )
}
