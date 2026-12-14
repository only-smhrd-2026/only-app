/**
 * ELDER_MIND_001 — 내 마음 (11/23 시안 e-mind). 홈의 '내 마음' 칸에서 온다.
 * 위: 심심이가 본 이번 주(D139) + [지난 결과 보기].
 * 아래 '해 볼 것': 체크 5가지(PHQ-8 기본 — 할 차례면 노랑·'할 차례', PHQ-9 자세히, UCLA-3, GAD-7, SMCQ) + 기억력 놀이.
 * 점수는 보이지 않는다(NFR-DE-003). 지난 기록은 GET /api/elder/mood-history (종류마다 최근 5개, 얼굴·말만).
 * 12/3 사용자: 위의 '요즘 마음' 카드·'지난 마음' 줄(얼굴·날짜)은 뺌. 지난 결과는 B안 '감정 기록형' — 기록이 있는 날 하루씩,
 * 종류마다 얼굴·이름·결과 한 줄(누르면 읽음), [이전 기록]·[다음 기록] (GET /api/elder/mood-history/day).
 */
import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { api } from '../../api/client'
import type { ElderHomeOut, MoodHistoryDayOut, MoodHistoryOut, WeeklyNoteOut } from '../../api/types'
import { IC } from '../../components/ElderUi'
import { useLive, type ElderNavState } from '../../hooks/useElderSession'
import { say, stopSpeaking } from '../../lib/audio'
import { CHECKS, type CheckKind } from '../../lib/moodCheck'
import MindNote from './MindNote'
import './ELDER_MIND_001.css'

type Item = MoodHistoryOut['items'][number]
const DAYS = '일월화수목금토'
/** '2026-12-03' → '12월 3일 목요일' */
const dayName = (d: string) => {
  const [y, m, n] = d.split('-').map(Number)
  return `${m}월 ${n}일 ${DAYS[new Date(y, m - 1, n).getDay()]}요일`
}
const nameOf = (i: Item) => (i.kind === 'MEMGAME' ? '기억력 놀이' : i.kind === 'PHQ8' ? CHECKS.PHQ9.name : CHECKS[i.kind].name)
const lineOf = (i: Item) => `${nameOf(i)}, ${i.title}`
const isPhq = (i: Item) => i.kind === 'PHQ8' || i.kind === 'PHQ9'
/** 들어올 때 읽어 드릴 '심심이가 본 이번 주' */
const noteSay = (n: WeeklyNoteOut) => `심심이가 본 이번 주예요. ${n.state} ${n.plan ?? ''} ${n.rows.map((r) => r.text).join(' ')}`

export default function ELDER_MIND_001() {
  const nav = useNavigate()
  const loc = useLocation()
  const live = useLive()
  const [home, setHome] = useState<ElderHomeOut | undefined>((loc.state as ElderNavState | null)?.home)
  const [items, setItems] = useState<Item[]>()
  const speed = Number(home?.settings.tts_speed) || 0.9
  const due = !!home?.mood_due
  const [note, setNote] = useState<WeeklyNoteOut | null>() // 심심이가 본 이번 주 (D139). null = 못 받음 → 이 칸만 숨김

  useEffect(() => {
    // 새로고침이면 홈 정보(할 차례·말 빠르기)를 다시 읽는다. 할 차례는 체크를 마치고 돌아오면 바뀌므로 늘 새로
    api<ElderHomeOut>('/api/elder/home').then((h) => live.current && setHome(h)).catch(() => {})
    api<MoodHistoryOut>('/api/elder/mood-history')
      .then((r) => live.current && setItems(r.items))
      .catch(() => live.current && setItems([]))
    api<WeeklyNoteOut>('/api/elder/weekly-note')
      .then((n) => live.current && setNote(n))
      .catch(() => live.current && setNote(null))
  }, [live])

  const phq = (items ?? []).filter(isPhq) // 새것 먼저
  const now = phq[0] // 기분 버튼의 '지난번' 줄

  useEffect(() => {
    if (!items || note === undefined) return
    void say(`내 마음이에요. ${note ? `${noteSay(note)} ` : ''}${due ? '기분 여쭤볼 차례예요. ' : ''}해 볼 것을 눌러 주세요.`, speed)
    return () => stopSpeaking()
    // 기록·이번 주를 다 받은 뒤 한 번만 읽는다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [items, note])

  const last = (k: CheckKind) => (k === 'PHQ9' ? now : items?.find((i) => i.kind === k)) // 기분은 예전 PHQ8 결과도
  const start = (kind: CheckKind) => nav('/elder/mood-check', { state: { home, kind } })
  // [지난 결과 보기] (11/25 실사용: 결과를 다시 볼 곳이 안 보였다). 방문 기록으로 열어서 뒤로 키·위 [뒤로]가 이 판만 닫는다 (12/4)
  const results = !!(loc.state as { results?: boolean } | null)?.results
  const showResults = () => nav(loc.pathname, { state: { ...(loc.state ?? {}), home, results: true } })

  const [day, setDay] = useState<MoodHistoryDayOut | null>() // 지난 결과 하루 (12/3 B안). null = 못 받음

  useEffect(() => {
    if (results) void openDay()
    else {
      stopSpeaking()
      setDay(undefined)
    }
    // 판을 열고 닫을 때만
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [results])

  async function openDay(to?: string) {
    stopSpeaking()
    const got = await api<MoodHistoryDayOut>(`/api/elder/mood-history/day${to ? `?day=${to}` : ''}`).catch(() => null)
    if (!live.current) return
    setDay(got)
    void say(got?.day ? `${dayName(got.day)} 기록이에요. ${got.items.map(lineOf).join('. ')}` : '아직 해 본 것이 없어요.', speed)
  }

  if (results)
    return (
      <main className="elder mind-page">
        <h1>지난 결과</h1>
        {day?.day ? (
          <>
            <p className="mind-day">{dayName(day.day)}</p>
            <ul className="mind-rec">
              {day.items.map((i, n) => (
                <li key={`${i.kind}${n}`}>
                  <button type="button" onClick={() => void say(lineOf(i), speed)}>
                    <span className="elder-face" aria-hidden="true">{i.face}</span>
                    <b>{nameOf(i)}</b>
                    <span className="mind-rec-say">{i.title}</span>
                    <span className="mind-rec-spk" aria-hidden="true">{IC.spk}</span>
                  </button>
                </li>
              ))}
            </ul>
            <div className="elder-row">
              <button type="button" className="elder-btn elder-btn--secondary mind-grow" disabled={!day.prev_day} onClick={() => void openDay(day.prev_day!)}>
                ‹ 이전 기록
              </button>
              <button type="button" className="elder-btn mind-grow" disabled={!day.next_day} onClick={() => void openDay(day.next_day!)}>
                다음 기록 ›
              </button>
            </div>
          </>
        ) : (
          <p className="elder-text">{day === null ? '지난 결과를 불러오지 못했어요.' : day === undefined ? '' : '아직 해 본 것이 없어요.'}</p>
        )}
        <button type="button" className="elder-btn elder-btn--secondary" onClick={() => nav(-1)}>닫기</button>
      </main>
    )

  return (
    <main className="elder mind-page">
      <h1>내 마음</h1>
      {note && <MindNote note={note} speed={speed} />}
      {!!items?.length && (
        <button type="button" className="elder-btn elder-btn--secondary elder-btn--sm" onClick={showResults}>
          지난 결과 보기
        </button>
      )}
      <h2 className="elder-eyebrow">해 볼 것</h2>
      <div className="elder-col">
        {(Object.keys(CHECKS) as CheckKind[]).map((k) => {
          const c = CHECKS[k]
          const todo = k === 'PHQ9' && due
          const before = last(k)
          return (
            <button key={k} type="button" className={`elder-btn elder-btn--wide${todo ? '' : ' elder-btn--secondary'}`} onClick={() => start(k)}>
              <span className="elder-lead mind-emoji" aria-hidden="true">{c.emoji}</span>
              <span className="mind-tl">
                {c.name}
                <small>{c.info}{todo ? ' · 할 차례' : ''}</small>
                {before && <small>지난번 · {before.title}</small>}
              </span>
              <span className="elder-go">{IC.next}</span>
            </button>
          )
        })}
        <button type="button" className="elder-btn elder-btn--wide elder-btn--secondary" onClick={() => nav('/elder/mind/memory-game', { state: { home } })}>
          <span className="elder-lead mind-emoji" aria-hidden="true">🧩</span>
          <span className="mind-tl">기억력 놀이</span>
          <span className="elder-go">{IC.next}</span>
        </button>
      </div>
    </main>
  )
}
