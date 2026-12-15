/**
 * WEEKLY_001 — 주간 이야기 (FR-FD-007). 12/3 편지형 (D138, 시안 설계자료/목업_1203_주간이야기 — 사용자 결정 전부 추천안):
 *   편지 — 대표 사진(그 주에 가장 많이 말씀하신 사진) + 신호 한 줄(평소가 아니면 띠 색과 함께, 급한 알림이면 언제·누가 연락)
 *          + 하신 이야기 2~3줄(일요일 주간 AI 의 story). 평소면 신호 대신 결론 한 줄
 *   이번 주 이야기 — 이야기 카드(qa_list) 최대 4장을 옆으로 넘겨 봄 (D133 뒤 화면에서 빠졌던 것을 되살림, ♡·댓글은 없음)
 *   심심이의 추천 — 바로 하는 일 하나(버튼) + 작은 줄 하나
 *   심심이 — 큰 상자 하나 안에 한 일 · 할 일 · 부탁한 질문을 선으로 나눔 (12/15, 같은 질문의 답은 한 묶음)
 *   평소와 달라요 — 다른 줄만 문장 + 6주 작은 막대, 12줄은 '전체 12개 보기' 안
 * 판단·할 일·추천은 전부 서버(services/weekly_agent·weekly_report) 코드 규칙이다. 지난 주·다음 주 넘기기는 그대로.
 */
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, Navigate, useParams, useSearchParams } from 'react-router-dom'
import { api, ApiError } from '../../api/client'
import type { WeeklyAnswer, WeeklyChatOut, WeeklyOut, WeeklyRec, WeeklyRow } from '../../api/types'
import FamIcon from '../../components/FamIcon'
import Sim from '../../components/Sim'
import { useFamily } from '../../hooks/useFamily'
import { useFetch } from '../../hooks/useFetch'
import { markWeeklySeen } from '../../lib/weeklySeen'
import './WEEKLY_001.css'

// 일정 챙기기(PLAN)도 누르면 전화 앱이라 전화 그림 (12/3)
const REC_ICON = { CALL: 'phone', PLAN: 'phone', PHOTO: 'imagePlus', NEWS: 'pencil', ASK: 'chat' } as const
const BTN = { CALL: '전화', PLAN: '전화', PHOTO: '올리기', NEWS: '쓰기', ASK: '부탁' } as const
const WEEKLY_CHAT_HISTORY = 6 // 서버 config WEEKLY_CHAT_HISTORY 와 같게 — 앞선 말 몇 줄을 같이 보낸다
const WEEKLY_CARDS = 4 // 이야기 카드 최대 수 (12/3 사용자)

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

function Week({ data, roomId, onWeek, reload }: { data: WeeklyOut; roomId: number; onWeek: (week: string) => void; reload: () => void }) {
  const r = data.report
  const { room } = useFamily()
  const hon = room?.elder_honorific ?? '어르신'
  const [chat, setChat] = useState(false)
  const [lines, setLines] = useState<Line[]>([]) // 묻기 창을 닫았다 열어도 이 주를 보는 동안은 남는다
  const [toast, setToast] = useState(false) // 답 카드를 닫은 뒤 잠깐 (12/10)
  useEffect(() => {
    if (!toast) return
    const t = setTimeout(() => setToast(false), 2500)
    return () => clearTimeout(t)
  }, [toast])
  const start = new Date(data.week_start + 'T00:00:00')
  const end = new Date(start)
  end.setDate(start.getDate() + 6)
  const fmt = (d: Date) => d.toLocaleDateString('ko-KR', { month: 'long', day: 'numeric' })
  const latest = data.next_week_start === null
  const weekLabel = `${start.getMonth() + 1}월 ${['첫째', '둘째', '셋째', '넷째', '다섯째'][Math.floor((start.getDate() - 1) / 7)]} 주`
  // 지난 주를 볼 때는 추천을 숨긴다 — 이미 지난 일 (12/3)
  const recs = latest ? r.recs : []
  const cards = data.qa_list.slice(0, WEEKLY_CARDS)
  const day = (ymd: string) => new Date(ymd + 'T00:00:00').toLocaleDateString('ko-KR', { month: 'long', day: 'numeric', weekday: 'short' })

  return (
    <main className="fam-stack weekly-screen">
      <nav className="weekly-nav" aria-label="주간 이야기 기간">
        <button type="button" className="fam-icon-btn weekly-prev" aria-label="지난 주" disabled={data.prev_week_start === null}
          onClick={() => data.prev_week_start && onWeek(data.prev_week_start)}><FamIcon name="chevRight" /></button>
        <div aria-live="polite"><h1>{weekLabel}</h1><small>{fmt(start)} – {fmt(end)}</small></div>
        <button type="button" className="fam-icon-btn" aria-label="다음 주" disabled={data.next_week_start === null}
          onClick={() => data.next_week_start && onWeek(data.next_week_start)}><FamIcon name="chevRight" /></button>
      </nav>

      {latest && data.new_answers.length > 0 && <Answers items={data.new_answers} hon={hon} reload={reload} onDone={() => setToast(true)} />}
      {toast && <p className="wk-toast" role="status">아래 ‘부탁한 질문’에 남아 있어요</p>}

      {/* 12/3 편지형 (시안 설계자료/목업_1203_주간이야기): 대표 사진 + 신호 한 줄 + 하신 이야기. 숫자는 맨 아래 */}
      <section className={`fam-card wk-letter ${r.level}`}>
        {r.letter.photo ? (
          <div className="wk-lphoto"><img src={r.letter.photo.url} alt="" /><span>가장 오래 이야기하신 사진</span></div>
        ) : (
          <div className="wk-lphoto sim"><Sim face={r.level === 'calm' ? 'joy' : 'ask'} size={96} /></div>
        )}
        <div className="wk-lbody">
          {r.letter.signal && (
            <p className={`wk-sig ${r.level}`}>
              <b>{r.letter.signal.line}</b>
              {r.letter.signal.sub && <small>{r.letter.signal.sub}</small>}
            </p>
          )}
          {!r.letter.signal && <h2 className="wk-head">{r.headline}</h2>}
          {r.story && <p className="wk-sum">{r.story}</p>}
        </div>
      </section>

      <h2 className="wk-h">{latest ? '이번 주' : '그 주'} 이야기{cards.length > 0 && <small>{cards.length}개</small>}</h2>
      {cards.length ? (
        <div className="wk-rail" tabIndex={0} aria-label={`${latest ? '이번 주' : '그 주'} 이야기`}>
          {cards.map((c) => (
            <article key={c.session_id + c.question} className="fam-card wk-story">
              {/* 잡담처럼 사진 없는 이야기는 같은 칸에 심심이 — 카드 모양을 맞춘다 (12/14) */}
              {c.photo_url ? <img src={c.photo_url} alt="" /> : <div className="wk-ssim"><Sim face="joy" size={96} /></div>}
              <div>
                <small>{day(c.date)}</small>
                <q>{c.question}</q>
                <b>{c.answer}</b>
              </div>
            </article>
          ))}
        </div>
      ) : (
        <p className="fam-card wk-empty">{latest ? '이번 주' : '그 주'}엔 나눈 이야기가 없어요.</p>
      )}

      {recs.length > 0 && <Recs recs={recs} roomId={roomId} weekStart={data.week_start} reload={reload} />}

      <SimBox report={r} />

      <h2 className="wk-h">평소와 달라요</h2>
      <Diff rows={r.rows} />
      <p className="wk-foot">앞 2주와 비교 · 의료 진단 아님</p>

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
      mark(a.kind === 'ASK' ? '부탁했어요' : '계획에 넣었어요')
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
                        {x.out.action.kind === 'ASK' ? '부탁' : '계획에 넣기'}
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

/** 숫자 + 단위 — 0 은 '없음', 소수는 '6단어쯤' (시안) */
function show(v: number | string | null, unit: string): string {
  if (v === null) return '—'
  if (typeof v === 'string' || !unit) return String(v)
  if (unit === '%') return `${Math.round(v)}%`
  if (v === 0) return '없음'
  return Number.isInteger(v) ? `${v}${unit}` : `${Math.round(v)}${unit}쯤`
}

/** 평소와 달라요 (12/3) — 다른 줄만 문장으로 + 6주 작은 막대. 12줄 전부는 '전체 12개 보기' 안 */
/** 12/10 맨 위 '답이 왔어요' (시안 설계자료/목업_1210_여쭤보기답) — 내가 아직 확인 안 한 여쭤보기 답.
 *  [확인했어요] = 그 답 알림들을 읽음으로 → 나한테서만 사라진다. 답 줄은 아래 '부탁한 질문'에 남는다 */
function Answers({ items, hon, reload, onDone }: { items: WeeklyAnswer[]; hon: string; reload: () => void; onDone: () => void }) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const day = new Date(items[0].date + 'T00:00:00').toLocaleDateString('ko-KR', { month: 'long', day: 'numeric' })
  async function check() {
    setBusy(true)
    setErr('')
    const done = await Promise.allSettled(items.map((a) => api('/api/notifications/' + a.notification_id + '/read', { method: 'POST' })))
    setBusy(false)
    if (done.some((d) => d.status === 'rejected')) setErr('확인하지 못했어요. 다시 눌러 주세요.')
    else onDone()
    reload()
  }
  return (
    <section className="fam-card wk-ans" aria-label={`${hon} 답`}>
      <h2>{hon} 답이 왔어요<small>{day}</small></h2>
      {items.map((a) => (
        <div key={a.notification_id} className="wk-qa">
          <small>{a.mine ? '내가 부탁한 질문' : `${a.who}님이 부탁한 질문`}</small>
          <q>{a.question}</q>
          {a.answer ? <b>“{a.answer}”</b>
            : <p>{a.urgent ? '답을 들었어요. 급한 알림을 확인해 주세요.' : '답을 들었어요. 내용은 전하지 않아요.'}</p>}
        </div>
      ))}
      {err && <p className="wk-ans-err" role="alert">{err}</p>}
      <button type="button" disabled={busy} onClick={check}>확인했어요</button>
    </section>
  )
}

function Diff({ rows }: { rows: WeeklyRow[] }) {
  const [all, setAll] = useState(false)
  const moved = rows.filter((x) => x.state !== 'same')
  return (
    <section className="fam-card wk-diff">
      {moved.length ? moved.map((x) => {
        const trend = (x.trend ?? []).map((t) => t.value ?? 0)
        const top = Math.max(1, ...trend)
        return (
          <div key={x.key} className={`wk-dr ${x.state}`}>
            <div><b>{x.name}</b><span>{x.say ?? `${show(x.now, x.unit)} · 평소 ${show(x.base, x.unit)}`}</span></div>
            {trend.length > 1 && (
              <span className="wk-spark" role="img" aria-label={`${x.name} 6주 흐름 ${trend.join(', ')}`}>
                {trend.map((v, i) => <i key={i} style={{ height: `${Math.max((v / top) * 100, 7)}%` }} />)}
              </span>
            )}
          </div>
        )
      }) : <div className="wk-dr"><div><b>평소와 비슷했어요</b></div></div>}
      <button type="button" className="wk-tmore" aria-expanded={all} onClick={() => setAll((v) => !v)}>
        {all ? '접기' : `전체 ${rows.length}개 보기`}
      </button>
      {all && (
        <table className="wk-all">
          <tbody>
            {rows.map((x) => (
              <tr key={x.key}><td>{x.name}</td><td>{show(x.now, x.unit)}</td></tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}

/** 심심이의 추천 — 카드를 누르면 바로 한다(전화 앱·사진 올리기·소식 쓰기·심심이에게 부탁) */
function Recs({ recs, roomId, weekStart, reload }: { recs: WeeklyRec[]; roomId: number; weekStart: string; reload: () => void }) {
  const { room } = useFamily()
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
      setMsg(e instanceof ApiError ? e.message : '부탁하지 못했어요. 다시 해 주세요')
    }
    setBusy(false)
  }

  // 12/3 시안: 바로 하는 일 하나(버튼) + 작은 줄 하나까지만
  // 안부 전화 + 일정 챙기기는 둘 다 같은 전화라 한 줄로 — 일정은 전화 줄 아래 작은 글씨 (12/14)
  const plan = recs[0].kind === 'CALL' && recs[1]?.kind === 'PLAN' ? recs[1] : undefined
  const [main, small] = plan ? [recs[0], recs[2]] : recs
  const go = (x: WeeklyRec, body: ReactNode, cls: string) =>
    x.kind === 'PHOTO' ? <Link className={cls} to="/upload">{body}</Link>
      : x.kind === 'NEWS' ? <Link className={cls} to="/fdiary">{body}</Link>
        : x.kind === 'ASK' ? <button type="button" className={cls} disabled={busy} onClick={() => ask(x.question!)}>{body}</button>
          // 어르신 번호가 있으면 바로 걸고, 없으면 번호 넣는 가족방 설정으로 — 빈 tel: 은 아이폰에서 오류 창 (12/13)
          : room?.elder_phone ? <a className={cls} href={`tel:${room.elder_phone}`}>{body}</a>
            : <Link className={cls} to={`/groups/${roomId}/members`}>{body}</Link>
  // 여쭤보기 두 줄이면 설명(why)은 위 줄에만 — 같은 글이 되풀이되지 않게 (12/15)
  const text = (x: WeeklyRec) => (
    <span className="tx"><b>{x.title}</b>{!(x === small && x.why === main.why) && <span>{x.why}</span>}{x.note && <small>{x.note}</small>}</span>
  )
  return (
    <>
      <h2 className="wk-h">심심이의 추천</h2>
      <section className="fam-card wk-rec">
        <div className="wk-rrow">
          <span className="ic"><FamIcon name={REC_ICON[main.kind]} /></span>
          {plan ? (
            <span className="tx">
              <b>{main.title}</b><span>{main.why}</span>
              <small>일정도 여쭤보세요: {plan.why}</small>{plan.note && <small>{plan.note}</small>}
            </span>
          ) : text(main)}
          {go(main, BTN[main.kind], 'wk-go')}
        </div>
        {small && go(small, <><span className="ic"><FamIcon name={REC_ICON[small.kind]} /></span>{text(small)}<FamIcon name="chevRight" /></>, 'wk-rrow small')}
        {msg && <p className="fam-error" role="alert">{msg}</p>}
      </section>
    </>
  )
}

/** 심심이 (12/15) — 큰 상자 하나에 한 일 · 할 일 · 부탁한 질문. 빈 칸은 안 보인다.
 *  가족이 부탁한 질문은 같은 질문이면 한 번만 쓰고 답을 아래에 모은다(같은 질문을 여러 번 여쭤 4줄씩 되풀이되던 것) */
function SimBox({ report: r }: { report: WeeklyOut['report'] }) {
  const done = [
    ...(r.log ?? []).filter((item) => item.care_event).map((item) => ({ text: item.text, after: item.day })),
    ...r.results.filter((x) => !x.who.endsWith('님 부탁')),
  ]
  const asks = new Map<string, { q: string; who: string; answers: string[] }>()
  for (const x of r.results.filter((x) => x.who.endsWith('님 부탁'))) {
    const q = /^‘(.+)’ 여쭤보기$/.exec(x.text)?.[1] ?? x.text // 서버 weekly_agent._results 의 글 모양
    const g = asks.get(x.who + '\n' + q) ?? { q, who: x.who, answers: [] }
    g.answers.push(x.after)
    asks.set(x.who + '\n' + q, g)
  }
  if (!done.length && !r.plan.length && !asks.size) return null
  return (
    <>
      <h2 className="wk-h">심심이</h2>
      <section className="fam-card wk-sim">
        {done.length > 0 && (
          <div><h3>한 일</h3>
            {done.map((x, k) => <p key={k}><i aria-hidden="true">✓</i><span>{x.text}</span><small>{x.after}</small></p>)}
          </div>
        )}
        {r.plan.length > 0 && (
          <div><h3>할 일</h3>
            {r.plan.map((p) => <p key={p.id}><i aria-hidden="true">→</i><span>{p.text}</span></p>)}
          </div>
        )}
        {asks.size > 0 && (
          <div><h3>부탁한 질문</h3>
            {[...asks].map(([key, g]) => (
              <div key={key} className="wk-asked">
                <q>{g.q}</q>
                <small>{g.who}{g.answers.length > 1 && ` · 답 ${g.answers.length}번`}</small>
                <ul>{g.answers.map((a, k) => <li key={k}>{a}</li>)}</ul>
              </div>
            ))}
          </div>
        )}
      </section>
    </>
  )
}
