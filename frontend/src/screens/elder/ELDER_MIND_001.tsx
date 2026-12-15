/**
 * ELDER_MIND_001 — 내 마음 (11/23 시안 e-mind). 홈의 '내 마음' 칸에서 온다.
 * 12/15 B안(사용자 고름, 목업 설계자료/목업_1215_내마음): 심심이 말 한 줄 + 홈과 같은 2×3 칸 —
 * 기분(PHQ-9, 할 차례면 노랑·'오늘')·외로움(UCLA-3)·걱정(GAD-7)·기억력(SMCQ)·기억력 놀이·지난 기록.
 * '심심이가 본 이번 주'(D139) 보고서는 어르신 화면에서 뺌 — 가족 주간 이야기에만 (효돌처럼 보고서는 보호자 쪽).
 * 점수는 보이지 않는다(NFR-DE-003). 지난 기록은 GET /api/elder/mood-history (종류마다 최근 5개, 얼굴·말만).
 * 12/3 사용자: 위의 '요즘 마음' 카드·'지난 마음' 줄(얼굴·날짜)은 뺌. 지난 결과는 B안 '감정 기록형' — 기록이 있는 날 하루씩,
 * 종류마다 얼굴·이름·결과 한 줄(누르면 읽음), [이전 기록]·[다음 기록] (GET /api/elder/mood-history/day).
 */
import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { api } from '../../api/client'
import type { ElderHomeOut, MoodHistoryDayOut, MoodHistoryOut } from '../../api/types'
import { Bub, IC } from '../../components/ElderUi'
import Sim from '../../components/Sim'
import { useLive, type ElderNavState } from '../../hooks/useElderSession'
import { say, stopSpeaking } from '../../lib/audio'
import { CHECKS, type CheckKind } from '../../lib/moodCheck'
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

export default function ELDER_MIND_001() {
  const nav = useNavigate()
  const loc = useLocation()
  const live = useLive()
  const [home, setHome] = useState<ElderHomeOut | undefined>((loc.state as ElderNavState | null)?.home)
  const [items, setItems] = useState<Item[]>()
  const speed = Number(home?.settings.tts_speed) || 0.9
  const due = !!home?.mood_due

  useEffect(() => {
    // 새로고침이면 홈 정보(할 차례·말 빠르기)를 다시 읽는다. 할 차례는 체크를 마치고 돌아오면 바뀌므로 늘 새로
    api<ElderHomeOut>('/api/elder/home').then((h) => live.current && setHome(h)).catch(() => {})
    api<MoodHistoryOut>('/api/elder/mood-history')
      .then((r) => live.current && setItems(r.items))
      .catch(() => live.current && setItems([]))
  }, [live])

  // 심심이 말 한 줄 (12/15: '심심이가 본 이번 주' 보고서는 어르신 화면에서 뺌 — 가족 주간 이야기에만)
  const bubble = due ? '오늘은 기분을 여쭤볼게요' : '오늘 마음은 어떠세요?'

  useEffect(() => {
    if (!items) return
    void say(`${bubble} ${due ? '노란 칸을 눌러 주세요.' : '해 보실 것을 눌러 주세요.'}`, speed)
    return () => stopSpeaking()
    // 기록을 받은 뒤 한 번만 읽는다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [items])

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
        <h1>지난 기록</h1>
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

  // 12/15 B안: 홈과 같은 2×3 칸(그림 + 낱말 하나). 할 차례인 기분 칸만 노랑 + '오늘'. 보고서·설명 글 없음
  const tile = (key: string, emoji: string, name: string, onClick: () => void, now = false) => (
    <button key={key} type="button" className={`ehome-tile${now ? ' now' : ''}`} onClick={onClick}>
      {now && <span className="mind-today">오늘</span>}
      <span className="ehome-art mind-art" aria-hidden="true">{emoji}</span>
      <b>{name}</b>
    </button>
  )
  return (
    <main className="elder elder--fit mind-page">
      <h1>내 마음</h1>
      <div className="mind-say">
        <Sim face="ask" size={96} className="elder-sim" />
        <Bub text={bubble} speed={speed} className="mind-bub" />
      </div>
      <div className="ehome-grid">
        {(Object.keys(CHECKS) as CheckKind[]).map((k) => tile(k, CHECKS[k].emoji, CHECKS[k].name, () => start(k), k === 'PHQ9' && due))}
        {tile('game', '🧩', '기억력 놀이', () => nav('/elder/mind/memory-game', { state: { home } }))}
        {tile('past', '📒', '지난 기록', showResults)}
      </div>
    </main>
  )
}
