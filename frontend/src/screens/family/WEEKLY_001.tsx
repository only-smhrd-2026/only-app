/**
 * WEEKLY_001 — 주간 이야기 (FR-FD-007). 12/2 판단과 다음 할 일 (D133, 시안 설계자료/목업_1202_에이전트주간/합친안_3.html):
 *   맨 위 — 결론 한 줄 · 요약, 신호(코드가 정한 calm·watch·care)는 카드 왼쪽 띠 색만 (12/2 꼬리표·심심이 말 뺌)
 *   이번 주 변화 — 표 12줄(영역별). 줄을 누르면 쉬운 문장·6주 막대(평소 점선)·판단 기준·이어진 할 일
 *   지난주에 한 일 — 전 → 후 · 심심이가 할 일 — 문장을 누르면 까닭 · 심심이의 추천 — 바로 하는 버튼 하나
 * 판단·할 일·추천은 전부 서버(services/weekly_agent) 코드 규칙이다. 지난 주·다음 주 넘기기는 그대로.
 * 11/30 A안의 칸 5개(대화·일기·가족 소식·사진첩·내 마음)와 '심심이가 한 일'·'이렇게 여쭤보세요'는 시안대로 뺐다
 * — 여쭤볼 질문은 추천 카드로 옮겼다.
 */
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, Navigate, useParams, useSearchParams } from 'react-router-dom'
import { api, ApiError } from '../../api/client'
import type { WeeklyChatOut, WeeklyOut, WeeklyRec, WeeklyResult, WeeklyRow, WeeklyState } from '../../api/types'
import FamIcon from '../../components/FamIcon'
import Sim from '../../components/Sim'
import { useFamily } from '../../hooks/useFamily'
import { useFetch } from '../../hooks/useFetch'
import { markWeeklySeen } from '../../lib/weeklySeen'
import './WEEKLY_001.css'

const STATE: Record<WeeklyResult['state'], string> = {
  good: '좋아짐', done: '답 받음', weak: '효과 적음', again: '다시 여쭘', closed: '마침', wait: '아직',
}
const GROUPS = ['안전', '마음·기분', '잠·기운', '말·대화', '가족 연결']
// 일정 챙기기(PLAN)도 누르면 전화 앱이라 전화 그림 (12/3)
const REC_ICON = { CALL: 'phone', PLAN: 'phone', PHOTO: 'imagePlus', NEWS: 'pencil', ASK: 'chat' } as const
const WEEKLY_CHAT_HISTORY = 6 // 서버 config WEEKLY_CHAT_HISTORY 와 같게 — 앞선 말 몇 줄을 같이 보낸다

export default function WEEKLY_001() {
  const { roomId } = useParams()
  const [params, setParams] = useSearchParams()
  const weekStart = params.get('week_start')
  // 방·주가 바뀌면 이전 응답을 비운다. 늦은 응답이나 읽음 표시가 다른 주에 섞이지 않게 한다.
  return (
    <WeeklyWeek key={`${roomId}:${weekStart ?? 'latest'}`} roomId={Number(roomId)} weekStart={weekStart}
      onWeek={(week) => setParams({ week_start: week })} />
  )
}

function WeeklyWeek({ roomId, weekStart, onWeek }: { roomId: number; weekStart: string | null; onWeek: (week: string) => void }) {
  const path = '/api/rooms/' + roomId + '/weekly' + (weekStart ? '?week_start=' + encodeURIComponent(weekStart) : '')
  const { data, error, reload } = useFetch<WeeklyOut>(path)
  // 설치형 앱으로 돌아오면 지금 보고 있는 주간 이야기를 다시 읽는다
  useEffect(() => {
    const onShow = () => {
      if (document.visibilityState !== 'visible') return
      reload()
    }
    document.addEventListener('visibilitychange', onShow)
    return () => document.removeEventListener('visibilitychange', onShow)
  }, [reload])

  // 가장 최근 주를 봤을 때만 적는다. 지난 주로 덮어 쓰면 가족 홈의 도착 띠가 다시 뜬다 (D70).
  useEffect(() => {
    if (data && data.next_week_start === null) markWeeklySeen(roomId, data.week_start)
  }, [data, roomId])

  if (error?.status === 401) return <Navigate to="/login" replace />
  if (error?.code === 'WEEKLY_NOT_FOUND')
    return (
      <main className="fam-stack weekly-screen">
        <h1 className="weekly-heading">주간 이야기</h1>
        <div className="weekly-empty"><Sim face="curious" size={96} /><b>아직 주간 이야기가 없어요</b><p>첫 주간 이야기는 일요일 저녁에 와요.</p></div>
      </main>
    )
  if (error)
    return (
      <main className="fam-stack weekly-screen">
        <h1 className="weekly-heading">주간 이야기</h1>
        <section className="fam-card weekly-empty">
          <p role="alert">{error.message}</p>
          <button type="button" className="fam-btn fam-btn--tonal" onClick={reload}>다시 시도</button>
          <Link className="fam-text-btn" to="/">가족 홈으로</Link>
        </section>
      </main>
    )
  if (!data) return (
    <main className="fam-stack weekly-screen" aria-busy="true">
      <h1 className="weekly-heading">주간 이야기</h1>
      <p className="weekly-empty" role="status">불러오는 중…</p>
    </main>
  )
  return <Week data={data} roomId={roomId} onWeek={onWeek} reload={reload} />
}

/** 표 줄의 '이어진 할 일'을 누르면 그 카드로 내려가 잠깐 노랗게 */
function goTo(id: string) {
  const el = document.getElementById('wk-' + id)
  if (!el) return
  el.scrollIntoView({ behavior: 'smooth', block: 'center' })
  el.animate([{ background: '#FFE9A6' }, { background: 'transparent' }], { duration: 1100 })
}

function Week({ data, roomId, onWeek, reload }: { data: WeeklyOut; roomId: number; onWeek: (week: string) => void; reload: () => void }) {
  const r = data.report
  const { room } = useFamily()
  const hon = room?.elder_honorific ?? '어르신'
  const [chat, setChat] = useState(false)
  const [lines, setLines] = useState<Line[]>([]) // 묻기 창을 닫았다 열어도 이 주를 보는 동안은 남는다
  const start = new Date(data.week_start + 'T00:00:00')
  const end = new Date(start)
  end.setDate(start.getDate() + 6)
  const fmt = (d: Date) => d.toLocaleDateString('ko-KR', { month: 'long', day: 'numeric' })
  const latest = data.next_week_start === null
  const weekLabel = `${start.getMonth() + 1}월 ${['첫째', '둘째', '셋째', '넷째', '다섯째'][Math.floor((start.getDate() - 1) / 7)]} 주`
  // 지난 주를 볼 때는 추천을 숨긴다 — 이미 지난 일 (12/3)
  const recs = latest ? r.recs : []
  // 표 줄에서 할 일 이름을 찾는 곳 — 심심이(p)·추천(r)
  const items: Record<string, { who: 's' | 'f'; text: string }> = Object.fromEntries([
    ...r.plan.map((p) => [p.id, { who: 's' as const, text: p.text }]),
    ...recs.map((x) => [x.id, { who: 'f' as const, text: x.title }]),
  ])

  return (
    <main className="fam-stack weekly-screen">
      <nav className="weekly-nav" aria-label="주간 이야기 기간">
        <button type="button" className="fam-icon-btn weekly-prev" aria-label="지난 주" disabled={data.prev_week_start === null}
          onClick={() => data.prev_week_start && onWeek(data.prev_week_start)}><FamIcon name="chevRight" /></button>
        <div aria-live="polite"><h1>{weekLabel}</h1><small>{fmt(start)} – {fmt(end)}</small></div>
        <button type="button" className="fam-icon-btn" aria-label="다음 주" disabled={data.next_week_start === null}
          onClick={() => data.next_week_start && onWeek(data.next_week_start)}><FamIcon name="chevRight" /></button>
      </nav>

      <section className={`fam-card wk-hero ${r.level}`}>
        <div className="wk-ah">
          <Sim face="thumbs" size={44} />
          <small>대화 {r.talk.sessions}번 · 일기 {r.diary.count}편</small>
        </div>
        {/* 12/2 사용자: '지켜봐요' 꼬리표·심심이 말('~여쭤볼게요')은 AI 티 → 카드 왼쪽 띠 색(wk-hero.calm·watch·care)만 */}
        <h2 className="wk-head">{r.headline}</h2>
        {r.story && <p className="wk-sum">{r.story}</p>}
      </section>

      <h2 className="wk-h">{latest ? '이번 주' : '그 주'} 변화</h2>
      <Changes rows={r.rows} items={items} now={latest ? '이번 주' : '그 주'} />

      {r.results.length > 0 ? (
        <>
          <h2 className="wk-h">지난주에 한 일</h2>
          <Results results={r.results} />
        </>
      ) : latest && data.prev_week_start === null && (
        <>
          <h2 className="wk-h">지난주에 한 일</h2>
          <p className="fam-card wk-empty">다음 주부터 보여 드려요.</p>
        </>
      )}

      {/* 지난 주는 그 주에 세운 할 일 기록 — '다음 대화' 꼬리표 없이 (12/3) */}
      <h2 className="wk-h">{latest ? '심심이가 할 일' : '그 주 심심이 할 일'}</h2>
      <section className="fam-card wk-plan">
        {r.plan.map((p) => <PlanRow key={p.id} id={p.id} text={p.text} when={latest ? p.when : ''} why={p.why} />)}
      </section>
      {/* 채팅은 '더 해 줘'(사진 주제)만 받는다 — 빼 달라는 부탁은 거절이라 '바꾸고 싶으면'이라고 쓰지 않는다 (12/3) */}
      {latest && <p className="wk-tnote">더 보고 싶은 사진은 심심이에게 말해 주세요.</p>}

      {recs.length > 0 && <Recs recs={recs} roomId={roomId} weekStart={data.week_start} reload={reload} />}
      <p className="wk-foot">의료적 평가가 아니에요.</p>

      <div className="wk-askbar">
        <button type="button" onClick={() => setChat(true)}>
          <Sim face="thumbs" size={34} /><span>심심이에게 물어보세요</span><i aria-hidden="true"><FamIcon name="chevRight" /></i>
        </button>
      </div>
      {chat && <Chat roomId={roomId} weekStart={data.week_start} hon={hon} lines={lines} setLines={setLines}
        reload={reload} onClose={() => setChat(false)} />}
    </main>
  )
}

type Line = { who: '가족' | '심심이'; text: string; out?: WeeklyChatOut; done?: string }

/** 심심이에게 묻기 (D134) — 대화는 저장하지 않는다(이 화면에 있는 동안만). 버튼은 서버가 붙인 것만 */
function Chat({ roomId, weekStart, hon, lines, setLines, reload, onClose }: {
  roomId: number; weekStart: string; hon: string; lines: Line[]; setLines: (f: (l: Line[]) => Line[]) => void
  reload: () => void; onClose: () => void
}) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [left, setLeft] = useState<number | null>(null)
  const box = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const chips = [`${hon} 요즘 어떠셔?`, '지난주에 해 본 건 어땠어?', '내가 뭘 하면 좋을까?', '심심이는 다음 주에 뭘 해?']

  useEffect(() => input.current?.focus(), [])
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose])
  useEffect(() => {
    box.current?.scrollTo({ top: box.current.scrollHeight })
  }, [lines, busy])

  async function send(message: string) {
    message = message.trim()
    if (!message || busy) return
    const history = lines.slice(-WEEKLY_CHAT_HISTORY).map(({ who, text }) => ({ who, text }))
    setLines((l) => [...l, { who: '가족', text: message }])
    setText('')
    setBusy(true)
    try {
      const out = await api<WeeklyChatOut>('/api/rooms/' + roomId + '/weekly/chat', { body: { week_start: weekStart, message, history } })
      setLeft(out.left)
      setLines((l) => [...l, { who: '심심이', text: out.text, out }])
    } catch (e) {
      setLines((l) => [...l, { who: '심심이', text: e instanceof ApiError ? e.message : '지금은 답하기 어려워요. 잠시 뒤에 다시 물어 주세요.' }])
    }
    setBusy(false)
  }

  // 답 아래 버튼 — 누르면 그 줄에 결과를 남긴다(같은 버튼 두 번 누르기 막기)
  async function act(i: number, out: WeeklyChatOut) {
    const a = out.action!
    const mark = (done: string) => setLines((l) => l.map((x, k) => (k === i ? { ...x, done } : x)))
    try {
      if (a.kind === 'ASK') await api('/api/rooms/' + roomId + '/weekly/asks', { body: { week_start: weekStart, question: a.question } })
      else await api('/api/rooms/' + roomId + '/weekly/requests', { body: { topic: a.topic } })
      mark(a.kind === 'ASK' ? '맡겼어요' : '계획에 넣었어요')
      reload()
    } catch (e) {
      mark(e instanceof ApiError ? e.message : '하지 못했어요. 다시 해 주세요')
    }
  }

  return (
    <>
      <button type="button" className="fam-scrim" aria-label="닫기" onClick={onClose} />
      <section className="fam-sheet wk-chat" role="dialog" aria-modal="true" aria-label="심심이에게 묻기">
        <div className="wk-chat-head">
          <Sim face="thumbs" size={36} /><b>심심이에게 묻기</b>
          <button type="button" className="fam-icon-btn" aria-label="닫기" onClick={onClose}><FamIcon name="close" /></button>
        </div>
        <div ref={box} className="wk-msgs" aria-live="polite">
          <p className="wk-bub s">궁금한 걸 물어보세요.</p>
          {lines.map((x, i) => x.who === '가족' ? <p key={i} className="wk-bub u">{x.text}</p> : (
            <div key={i} className="wk-bub s">
              <p>{x.text}</p>
              {x.out && x.out.sources.length > 0 && <div className="wk-src">{x.out.sources.map((s) => <span key={s}>{s}</span>)}</div>}
              {x.out?.action && (
                <div className="wk-act">
                  {x.out.action.kind === 'ASK' && <q>{x.out.action.question}</q>}
                  <small>{x.out.action.note}</small>
                  {x.done ? <p className="wk-done" role="status">{x.done}</p>
                    : x.out.action.kind === 'UPLOAD' ? <Link className="fam-btn fam-btn--primary" to="/upload">사진 올리기</Link>
                      : <button type="button" className="fam-btn fam-btn--primary" onClick={() => act(i, x.out!)}>
                        {x.out.action.kind === 'ASK' ? '여쭤보기 맡기기' : '계획에 넣기'}
                      </button>}
                </div>
              )}
            </div>
          ))}
          {busy && <p className="wk-bub s typing">찾는 중…</p>}
        </div>
        <form className="wk-chat-form" onSubmit={(e) => { e.preventDefault(); send(text) }}>
          <div className="wk-chips">{chips.map((c) => <button key={c} type="button" disabled={busy} onClick={() => send(c)}>{c}</button>)}</div>
          <div className="wk-inp">
            <textarea ref={input} rows={1} maxLength={100} value={text} placeholder={`${hon}에 대해 궁금한 걸 적어 주세요`}
              aria-label="심심이에게 물을 말" onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(text) } }} />
            <button type="submit" aria-label="보내기" disabled={busy || !text.trim()}><FamIcon name="chevRight" /></button>
          </div>
          <p className="wk-left">{left !== null && `오늘 ${left}번 남았어요 · `}의료 진단이 아니에요</p>
        </form>
      </section>
    </>
  )
}

/** 표 상태 칸 (12/2) — '평소·지켜봄·살펴봄' 대신 숫자가 어떻게 바뀌었는지만. 색(state)은 그대로.
 *  평소 값이 없거나 숫자가 같은데 걸린 줄은 빈칸·'같아요' 대신 상태 이름 (12/3) */
function moved(x: WeeklyRow): string {
  const flag = x.state === 'care' ? '살펴봄' : x.state === 'watch' ? '지켜봄' : ''
  if (x.base === null) return flag
  const word = typeof x.base !== 'number' || typeof x.now !== 'number'
    ? (x.base === x.now ? '같아요' : '달라졌어요')
    : x.now > x.base ? '늘었어요' : x.now < x.base ? '줄었어요' : '같아요'
  return word === '같아요' && flag ? flag : word // 숫자는 같아도 걸린 줄(일주일 내내 대화 없음)에 '같아요'를 쓰지 않는다
}

/** 숫자 + 단위 — 0 은 '없음', 소수는 '6단어쯤' (시안) */
function show(v: number | string | null, unit: string): string {
  if (v === null) return '—'
  if (typeof v === 'string' || !unit) return String(v)
  if (unit === '%') return `${Math.round(v)}%`
  if (v === 0) return '없음'
  return Number.isInteger(v) ? `${v}${unit}` : `${Math.round(v)}${unit}쯤`
}

/** 이번 주 변화 — 평소와 다른 줄만 먼저, 첫 다른 줄은 펼쳐 둔다 */
function Changes({ rows, items, now }: { rows: WeeklyRow[]; items: Record<string, { who: 's' | 'f'; text: string }>; now: string }) {
  const [all, setAll] = useState(false)
  const [open, setOpen] = useState(() => rows.find((x) => x.state !== 'same')?.key ?? null)
  const same = rows.filter((x) => x.state === 'same').length
  const shown = rows.filter((x) => all || x.state !== 'same')
  const tone = (s: WeeklyState) => (s === 'watch' ? ' watchr' : s === 'care' ? ' carer' : '')
  return (
    <>
      <section className="fam-card wk-tbwrap">
        <table className="wk-tb">
          <colgroup><col style={{ width: '40%' }} /><col style={{ width: '18%' }} /><col style={{ width: '20%' }} /><col style={{ width: '22%' }} /></colgroup>
          <thead><tr><th scope="col">항목</th><th scope="col">평소</th><th scope="col">{now}</th><th scope="col">상태</th></tr></thead>
          <tbody>
            {GROUPS.map((g) => {
              const list = shown.filter((x) => x.group === g)
              if (!list.length) return null
              return [
                <tr key={g} className="grp"><th colSpan={4} scope="rowgroup">{g}</th></tr>,
                ...list.flatMap((x) => {
                  const on = open === x.key
                  // 줄 전체를 누르면 펼친다. 키보드는 첫 칸 버튼(누르면 줄까지 올라온다)
                  const row = (
                    <tr key={x.key} className={`ir${tone(x.state)}${on ? ' on' : ''}`} onClick={() => setOpen(on ? null : x.key)}>
                      <td><button type="button" aria-expanded={on}>{x.name}</button></td>
                      <td>{show(x.base, x.unit)}</td>
                      <td className="now">{show(x.now, x.unit)}</td>
                      <td>{moved(x) && <span className={`wk-vd ${x.state}`}>{moved(x)}</span>}</td>
                    </tr>
                  )
                  if (!on) return [row]
                  return [row, (
                    <tr key={x.key + ':det'} className={`det${tone(x.state)}`}>
                      <td colSpan={4}>
                        <p className="wk-say">{x.say ?? '평소와 비슷해요.'}</p>
                        {x.trend && x.trend.length > 1 && <Bars row={x} now={now} />}
                        <p className="wk-crit">기준: {x.rule}</p>
                        {x.links.length > 0 && (
                          <div className="wk-tolist">
                            {x.links.filter((id) => items[id]).map((id) => (
                              <button key={id} type="button" className="wk-toi" onClick={() => goTo(id)}>
                                <span className={`who ${items[id].who}`}>{items[id].who === 's' ? '심심이' : '추천'}</span>
                                <span>{items[id].text}</span>
                                <FamIcon name="chevRight" />
                              </button>
                            ))}
                          </div>
                        )}
                      </td>
                    </tr>
                  )]
                }),
              ]
            })}
          </tbody>
        </table>
        {same > 0 && (
          <button type="button" className="wk-tmore" aria-expanded={all} onClick={() => setAll((v) => !v)}>
            {all ? '접기' : `변화 없는 항목 ${same}개`}
          </button>
        )}
      </section>
      <p className="wk-tnote">{rows.every((x) => x.base === null) ? '평소 값은 2주 뒤부터 보여 드려요' : '평소 = 지난 2주 평균'}</p>
    </>
  )
}

const BAR_COLOR: Record<WeeklyState, string> = { same: '#9B8A77', good: '#2F6B2A', watch: '#B87C00', care: '#A61B13' }

/** 6주 막대 — 마지막이 보는 주(상태 색), 점선은 평소 */
function Bars({ row, now }: { row: WeeklyRow; now: string }) {
  const trend = row.trend ?? []
  const n = trend.length
  const base = typeof row.base === 'number' ? row.base : null
  const top = Math.max(1, base ?? 0, ...trend.map((t) => t.value ?? 0))
  const h = (v: number) => Math.max((v / top) * 56, 2)
  const ago = (i: number) => (i === n - 1 ? now : i === n - 2 && now === '이번 주' ? '지난주' : `${n - 1 - i}주 전`)
  const said = trend.map((t, i) => `${ago(i)} ${t.value ?? '기록 없음'}`).join(', ')
  return (
    <div className="wk-bars" role="img" aria-label={`${row.name} 6주 흐름: ${said}`} style={{ gridTemplateColumns: `repeat(${n}, minmax(0, 1fr))` }}>
      {base !== null && <span className="base" style={{ bottom: 24 + (base / top) * 56 }}><em>평소 {show(base, row.unit)}</em></span>}
      {trend.map((t, i) => (
        <div key={t.week_start}>
          <b>{t.value === null ? '–' : Math.round(t.value * 10) / 10}</b>
          <i style={{ height: h(t.value ?? 0), background: i === n - 1 ? BAR_COLOR[row.state] : '#DCCFBD' }} />
          <span>{ago(i)}</span>
        </div>
      ))}
    </div>
  )
}

function Results({ results }: { results: WeeklyResult[] }) {
  return (
    <section className="fam-card wk-tbwrap">
      <table className="wk-tb rt">
        <colgroup><col style={{ width: '40%' }} /><col style={{ width: '38%' }} /><col style={{ width: '22%' }} /></colgroup>
        <thead><tr><th scope="col">한 일</th><th scope="col">전 → 후</th><th scope="col">결과</th></tr></thead>
        <tbody>
          {results.map((x, i) => (
            <tr key={i}>
              <td><b>{x.text}</b><small>{x.who}</small></td>
              <td className="ba"><s>{x.before}</s> → <b>{x.after}</b></td>
              <td><span className={`wk-vd ${x.state}`}>{STATE[x.state]}</span></td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}

/** 심심이가 할 일 한 줄 — 문장을 누르면 까닭 */
function PlanRow({ id, text, when, why }: { id: string; text: string; when: string; why: string }) {
  const [on, setOn] = useState(false)
  return (
    <div id={'wk-' + id} className={on ? 'wk-prow open' : 'wk-prow'}>
      <button type="button" aria-expanded={on} onClick={() => setOn((v) => !v)}>
        <b>{text}</b>{when && <small>{when}</small>}
        <FamIcon name="chevDown" />
      </button>
      {on && <p>{why}</p>}
    </div>
  )
}

/** 심심이의 추천 — 카드를 누르면 바로 한다(전화 앱·사진 올리기·소식 쓰기·심심이에게 맡기기) */
function Recs({ recs, roomId, weekStart, reload }: { recs: WeeklyRec[]; roomId: number; weekStart: string; reload: () => void }) {
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')

  async function ask(question: string) {
    if (busy) return
    setBusy(true)
    setMsg('')
    try {
      await api('/api/rooms/' + roomId + '/weekly/asks', { body: { week_start: weekStart, question } })
      reload()
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : '맡기지 못했어요. 다시 해 주세요')
    }
    setBusy(false)
  }

  const inner = (x: WeeklyRec): ReactNode => (
    <>
      <span className="ic"><FamIcon name={REC_ICON[x.kind]} /></span>
      <span className="tx"><b>{x.title}</b><span>{x.why}</span>{x.note && <small>{x.note}</small>}</span>
      <FamIcon name="chevRight" />
    </>
  )
  return (
    <section className="fam-card wk-rec">
      <h2>심심이의 추천</h2>
      {recs.map((x) => (
        <div key={x.id} id={'wk-' + x.id}>
          {x.kind === 'PHOTO' ? <Link className="wk-rrow" to="/upload">{inner(x)}</Link>
            : x.kind === 'NEWS' ? <Link className="wk-rrow" to="/fdiary">{inner(x)}</Link>
              : x.kind === 'ASK' ? <button type="button" className="wk-rrow" disabled={busy} onClick={() => ask(x.question!)}>{inner(x)}</button>
                // 번호 없이 전화 앱만 연다 (D57)
                : <a className="wk-rrow" href="tel:">{inner(x)}</a>}
        </div>
      ))}
      {msg && <p className="fam-error" role="alert">{msg}</p>}
    </section>
  )
}
