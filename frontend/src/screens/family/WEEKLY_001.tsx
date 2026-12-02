/**
 * WEEKLY_001 — 주간 이야기 (FR-FD-007). 11/30 A안 (D123, 시안 설계자료/목업_1130_주간이야기):
 *   맨 위 '심심이 주간 보고' — 신호(코드가 정한 평소와 같아요·지켜봐요·살펴봐요) · 결론 한 줄 · 요약 · 이번 주 심심이가 한 일
 *   · 이렇게 여쭤보세요 · [전화하기][심심이가 여쭤보기]. 걱정·안전은 여기에만.
 *   아래 '하신 것' — 할머니 홈과 같은 칸 5개(심심이와 대화·일기·가족 소식·사진첩·내 마음). 줄을 누르면 그 자리에 리포트,
 *   표시가 붙은 칸(평소와 다름)은 처음부터 열려 있다. 평소와 같으면 표시 없음.
 * 숫자는 서버(services/weekly_report)가 주고 문장 조각은 여기서 붙인다. 지난 주·다음 주 넘기기는 그대로.
 * 11/30 갤럭시 실사용 ⑥: 나눈 이야기 사진은 [크게] 표시 없이 작은 그림으로(겹쳐 깨져 보였음), 대화 칸 안에 리포트로.
 */
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, Navigate, useParams, useSearchParams } from 'react-router-dom'
import { api, ApiError } from '../../api/client'
import { MOOD_LABEL, type WeeklyOut, type WeeklyReport, type WeeklyTag, type WeeklyTrend } from '../../api/types'
import FamIcon from '../../components/FamIcon'
import MoodIcon from '../../components/MoodIcon'
import Sim from '../../components/Sim'
import { useFamily } from '../../hooks/useFamily'
import { useFetch } from '../../hooks/useFetch'
import { markWeeklySeen } from '../../lib/weeklySeen'
import { ART } from '../elder/ELDER_HOME_001'
import './WEEKLY_001.css'

// 'YYYY-MM-DD' 뒤에 T00:00:00을 붙여 날짜가 하루 밀리지 않게 한다.
const day = (iso: string, opts: Intl.DateTimeFormatOptions) => new Date(iso + 'T00:00:00').toLocaleDateString('ko-KR', opts)
const md = (iso: string) => `${Number(iso.slice(5, 7))}/${Number(iso.slice(8, 10))}`
const DAYS = ['월', '화', '수', '목', '금', '토', '일']
const LEVEL = { calm: '평소와 같아요', watch: '지켜봐요', care: '살펴봐요' } as const
type Area = 'talk' | 'diary' | 'news' | 'album' | 'mind'
const AREAS: [Area, string, ReactNode][] = [
  ['talk', '심심이와 대화', <Sim key="talk" face="ask" size={40} />],
  ['diary', '일기', ART.diary],
  ['news', '가족 소식', ART.news],
  ['album', '사진첩', ART.album],
  ['mind', '내 마음', ART.mind],
]
const GAME = '기억력 놀이'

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
  const { room } = useFamily()
  const r = data.report
  const hon = room?.elder_honorific ?? '어르신'
  const start = new Date(data.week_start + 'T00:00:00')
  const end = new Date(start)
  end.setDate(start.getDate() + 6)
  const fmt = (d: Date) => d.toLocaleDateString('ko-KR', { month: 'long', day: 'numeric' })
  const latest = data.next_week_start === null
  const weekLabel = `${start.getMonth() + 1}월 ${['첫째', '둘째', '셋째', '넷째', '다섯째'][Math.floor((start.getDate() - 1) / 7)]} 주`
  // 표시가 붙은 칸(평소와 다름)은 처음부터 펼친다
  const [open, setOpen] = useState(() => new Set(AREAS.map(([k]) => k).filter((k) => tagOf(r, k))))
  const toggle = (k: Area) =>
    setOpen((s) => {
      const n = new Set(s)
      if (!n.delete(k)) n.add(k)
      return n
    })

  return (
    <main className="fam-stack weekly-screen">
      <nav className="weekly-nav" aria-label="주간 이야기 기간">
        <button type="button" className="fam-icon-btn weekly-prev" aria-label="지난 주" disabled={data.prev_week_start === null}
          onClick={() => data.prev_week_start && onWeek(data.prev_week_start)}><FamIcon name="chevRight" /></button>
        <div aria-live="polite"><h1>{weekLabel}</h1><small>{fmt(start)} – {fmt(end)}</small></div>
        <button type="button" className="fam-icon-btn" aria-label="다음 주" disabled={data.next_week_start === null}
          onClick={() => data.next_week_start && onWeek(data.next_week_start)}><FamIcon name="chevRight" /></button>
      </nav>

      <Hero data={data} roomId={roomId} latest={latest} reload={reload} />

      <h2 className="wk-h">
        {hon}께서 {latest ? '이번 주' : '그 주'} 하신 것{' '}
        <small>{r.talk.cmp ? `${baseName(r)} 대비` : '다음 주부터 비교해 드려요'}</small>
      </h2>
      <section className="fam-card wk-areas">
        {AREAS.map(([k, name, art]) => {
          const on = open.has(k)
          const tag = tagOf(r, k)
          return (
            <div key={k} className={on ? 'wk-area open' : 'wk-area'}>
              <button type="button" className="wk-row" aria-expanded={on} onClick={() => toggle(k)}>
                <span className="wk-ico" aria-hidden="true">{art}</span>
                <span className="wk-row-text"><b>{name}</b><em>{summaryOf(k, r)}</em></span>
                {tag ? <Sig tone={tag.tone} text={tag.text} small /> : <span />}
                <FamIcon name="chevDown" className="wk-chev" />
              </button>
              {on && <div className="wk-more">{detailOf(k, data, hon)}</div>}
            </div>
          )
        })}
      </section>
      <p className="wk-foot">의료적 평가가 아니에요.</p>
    </main>
  )
}

const tagOf = (r: WeeklyReport, k: Area): WeeklyTag => (k === 'album' ? null : r[k].tag)

function Sig({ tone, text, small }: { tone: 'calm' | 'watch' | 'care'; text: string; small?: boolean }) {
  return <span className={`wk-sig ${tone}${small ? ' sm' : ''}`}><i aria-hidden="true" />{text}</span>
}

/** 맨 위 '심심이 주간 보고' */
function Hero({ data, roomId, latest, reload }: { data: WeeklyOut; roomId: number; latest: boolean; reload: () => void }) {
  const r = data.report
  const [choosing, setChoosing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const canAsk = latest && r.asks.length > 0 && !r.pending_ask

  async function ask(question: string) {
    if (busy) return
    setBusy(true)
    setMsg('')
    try {
      await api('/api/rooms/' + roomId + '/weekly/asks', { body: { week_start: data.week_start, question } })
      setChoosing(false)
      reload()
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : '맡기지 못했어요. 다시 해 주세요')
    }
    setBusy(false)
  }

  return (
    <section className="fam-card wk-hero">
      <div className="wk-ah">
        <Sim face="thumbs" size={44} />
        <div>
          <b>심심이 주간 보고</b>
          <small>대화 {r.talk.sessions}번 · 일기 {r.diary.count}편을 읽었어요</small>
        </div>
      </div>
      <Sig tone={r.level} text={LEVEL[r.level]} />
      <h2 className="wk-head">{r.headline}</h2>
      {r.story && <p className="wk-sum">{r.story}</p>}
      {data.notes?.lines.map((line) => <p key={line} className="wk-sum">{line}</p>)}

      {r.log.length > 0 && (
        <div className="wk-box">
          <p className="wk-boxh">{latest ? '이번 주' : '그 주'} 심심이가 한 일</p>
          <ol className="wk-log">
            {r.log.map((l, i) => (
              <li key={i} className={l.next ? 'next' : undefined}>
                <small>{l.day}</small><i aria-hidden="true" />
                <span>{l.text}{l.next && <em>예정</em>}</span>
              </li>
            ))}
          </ol>
        </div>
      )}

      {r.asks.length > 0 && (
        <div className="wk-box wk-asks">
          <p className="wk-boxh">이렇게 여쭤보세요</p>
          {r.asks.map((a) => (
            <div key={a} className="wk-ask">
              <q>{a}</q>
              {choosing && (
                <button type="button" className="fam-btn fam-btn--primary fam-btn--sm" disabled={busy} onClick={() => ask(a)}>
                  이 질문 맡기기
                </button>
              )}
            </div>
          ))}
        </div>
      )}
      {r.pending_ask && (
        <p className="wk-pending" role="status">
          <FamIcon name="check" />
          <span>‘{r.pending_ask.question}’ — 심심이가 다음 대화에서 여쭤보고 답을 알려 드려요</span>
        </p>
      )}
      {msg && <p className="fam-error" role="alert">{msg}</p>}

      <div className={canAsk ? 'wk-acts two' : 'wk-acts'}>
        {/* 번호 없이 전화 앱만 연다 (D57) */}
        <a className="fam-btn fam-btn--primary" href="tel:"><FamIcon name="phone" />전화하기</a>
        {canAsk && (
          <button type="button" className="fam-btn fam-btn--tonal" aria-pressed={choosing} onClick={() => setChoosing((v) => !v)}>
            {choosing ? '고르지 않기' : '심심이가 여쭤보기'}
          </button>
        )}
      </div>
    </section>
  )
}

/** 줄의 한 줄 요약 */
function summaryOf(k: Area, r: WeeklyReport): string {
  if (k === 'talk') return r.talk.sessions ? `${r.talk.days}일 · ${r.talk.sessions}번` : '이야기가 없었어요'
  if (k === 'diary') {
    if (!r.diary.count) return '일기가 없었어요'
    const low = r.diary.moods.filter((m) => m === 'UPSET' || m === 'LONELY').length
    return `${r.diary.count}편 · ${low >= 2 ? `속상 ${low}일` : `좋았어요 ${r.diary.good_days}일`}`
  }
  if (k === 'news') {
    const n = r.news.items.length
    if (!n) return '가족 소식이 없었어요'
    return r.news.heard === n ? `${n}개 다 들으셨어요` : `${n}개 중 ${r.news.heard}개 들으셨어요`
  }
  if (k === 'album') {
    const n = r.album.items.length
    return n ? `사진 ${photoCount(r)}장으로 이야기 ${n}번` : '이번 주는 안 보셨어요'
  }
  const checks = r.mind.items.filter((m) => m.name !== GAME).length
  const game = r.mind.items.find((m) => m.name === GAME)
  if (!checks && !game) return '이번 주는 하지 않으셨어요'
  return [checks ? `체크 ${checks}번` : '', game ? `기억력 놀이 ${gameTimes(game.text)}` : ''].filter(Boolean).join(' · ')
}

function Sub({ title, extra, children }: { title: string; extra?: ReactNode; children: ReactNode }) {
  return <div><p className="wk-sub"><span>{title}</span>{extra}</p>{children}</div>
}

/** 비교한 앞 주 이름 — 서버는 가족방이 생긴 뒤의 앞 주를 최대 2주(WEEKLY_BASE_WEEKS)까지 견준다. trend 는 그 주들 + 이번 주 */
const baseName = (r: WeeklyReport) => (r.talk.trend.length > 2 ? '지난 2주 평균' : '지난주')

const fmt = (v: number) => String(Math.round(v * 10) / 10)
const avg = (vs: number[]) => vs.reduce((s, v) => s + v, 0) / vs.length

// 요일별 대화량 색 띠 — 꿀 노랑 한 색 4단계(적음 → 많음). 정확한 횟수보다 '어느 날 많았고 없었나'를 본다 (시안 11/30)
const HEAT = ['#F5E2A8', '#ECC765', '#D49B1C', '#9A6700']

function Ramp() {
  return <span className="wk-ramp" aria-hidden="true">적음{HEAT.map((c) => <i key={c} style={{ background: c }} />)}많음</span>
}

/** 요일 7칸 — 많이 말씀하신 날일수록 진하다. 칸을 누르면(포커스) 횟수 */
function Heat({ perDay }: { perDay: number[] }) {
  const most = Math.max(1, ...perDay)
  return (
    <ol className="wk-heat">
      {perDay.map((n, i) => {
        const tip = `${DAYS[i]}요일 ${n ? `${n}번 말씀` : '대화 없음'}`
        const lv = n ? Math.ceil((n / most) * HEAT.length) : 0
        return (
          <li key={DAYS[i]} tabIndex={0} data-tip={tip} aria-label={tip}>
            <i className={lv ? undefined : 'z'} style={lv ? { background: HEAT[lv - 1] } : undefined} />
            <span aria-hidden="true">{DAYS[i]}</span>
          </li>
        )
      })}
    </ol>
  )
}

/** 숫자 카드 — 이번 주 값과 비교 기준 값. 10% 넘게 다르면 ▲▼ 만(판단하는 말은 칸 표시가 한다) */
function Stat({ label, now, was, unit, base }: { label: string; now: number | null; was: number | null; unit: string; base: string }) {
  const up = now !== null && was !== null && now > was
  const moved = now !== null && was !== null && Math.abs(now - was) / Math.max(was, 1) >= 0.1
  return (
    <div className="wk-stat">
      <span>{label}</span>
      <strong>
        {now === null ? '–' : fmt(now)}<small>{unit}</small>
        {moved && <em aria-label={up ? '늘었어요' : '줄었어요'}>{up ? '▲' : '▼'}</em>}
      </strong>
      {/* 비교할 앞 주가 없으면 '다음 주부터 비교해 드려요'는 제목 옆 한 곳에만 */}
      {was !== null && <p>{base} {fmt(was)}{unit}</p>}
    </div>
  )
}

/** 주별 흐름 꺾은선 — 마지막 점이 보는 주(진하게), 점선은 비교 기준(앞 주 최대 2주 평균). 기록 없는 주에서는 선을 끊는다 */
function Line({ trend, label }: { trend: WeeklyTrend; label: string }) {
  const box = useRef<HTMLDivElement>(null)
  const [w, setW] = useState(0)
  useEffect(() => {
    const el = box.current
    if (!el) return
    const ro = new ResizeObserver(() => setW(el.clientWidth))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  const n = trend.length
  const vals = trend.map((t) => t.value)
  const prior = vals.slice(Math.max(0, n - 3), n - 1)
  const base = prior.length && prior.every((v) => v !== null) ? avg(prior as number[]) : null
  const H = 112, L = 24, T = 22, B = 22
  const R = base === null ? 24 : 58
  const top = Math.max(1, base ?? 0, ...vals.map((v) => v ?? 0)) * 1.25
  const x = (i: number) => (n === 1 ? (L + w - R) / 2 : L + (i * (w - L - R)) / (n - 1))
  const y = (v: number) => T + (H - T - B) * (1 - v / top)
  const runs: string[][] = [[]]
  vals.forEach((v, i) => (v === null ? runs.push([]) : runs[runs.length - 1].push(`${x(i)},${y(v)}`)))
  const said = trend.map((t) => `${md(t.week_start)} ${t.value === null ? '기록 없음' : fmt(t.value)}`).join(', ')
  return (
    <div ref={box} className="wk-line">
        {w > 0 && (
          <svg viewBox={`0 0 ${w} ${H}`} role="img" aria-label={`${label}: ${said}`}>
            {base !== null && (
              <>
                <line x1={L - 10} x2={w - R + 6} y1={y(base)} y2={y(base)} className="ref" />
                <text x={w - R + 10} y={y(base) + 4} className="lab">{prior.length === 2 ? '2주 평균' : '지난주'}</text>
              </>
            )}
            {runs.filter((r) => r.length > 1).map((r) => <polyline key={r[0]} points={r.join(' ')} className="path" />)}
            {trend.map((t, i) => {
              const on = i === n - 1
              return (
                <g key={t.week_start} className={on ? 'on' : undefined}>
                  {t.value !== null && (
                    <>
                      <circle cx={x(i)} cy={y(t.value)} r={on ? 6 : 4} />
                      <text x={x(i)} y={y(t.value) - 11} className="val">{fmt(t.value)}</text>
                    </>
                  )}
                  <text x={x(i)} y={H - 4} className="week">{md(t.week_start)}</text>
                </g>
              )
            })}
          </svg>
        )}
    </div>
  )
}

function detailOf(k: Area, data: WeeklyOut, hon: string): ReactNode {
  const r = data.report
  if (k === 'talk') {
    return (
      <>
        <Sub title="요일별 대화량" extra={<Ramp />}><Heat perDay={r.talk.per_day} /></Sub>
        <div className="wk-stats">
          <Stat label="대화한 날" now={r.talk.days} was={r.talk.cmp?.days[0] ?? null} unit="일" base={baseName(r)} />
          <Stat label="평균 대답 길이" now={r.talk.avg_words} was={r.talk.cmp?.words[0] ?? null} unit="단어" base={baseName(r)} />
        </div>
        {r.keywords.length > 0 && (
          <Sub title="자주 나온 이야기"><div className="wk-chips">{r.keywords.map((w) => <span key={w}>{w}</span>)}</div></Sub>
        )}
        {/* 평균 대답 길이 = 어르신이 한 번 말씀하실 때 띄어쓰기 덩어리(어절) 평균 — 가족에게는 '단어'로 (avg_words) */}
        {r.talk.trend.length > 0 && (
          <Sub title="주별 평균 대답 길이" extra={<small className="wk-unit">단어</small>}>
            <Line trend={r.talk.trend} label="주별 평균 대답 길이" />
          </Sub>
        )}
        {data.qa_list.length > 0 && (
          <Sub title={`나눈 이야기${r.talk.photos ? ` · 회상 사진 ${r.talk.photos}장` : ''}`}>
            <ul className="wk-qa">
              {data.qa_list.map((c) => (
                <li key={c.session_id + ':' + c.source_turns.join(',')}>
                  {/* [크게] 표시를 겹치지 않은 작은 사진 (11/30 실사용 ⑥ — 72px 칸에 '크게'가 덮여 깨져 보였음) */}
                  {c.photo_url && <img className="wk-thumb" src={c.photo_url} alt="이야기한 사진" loading="lazy" />}
                  <div>
                    <small>{day(c.date, { month: 'long', day: 'numeric', weekday: 'short' })}</small>
                    <p className="wk-q">{c.question}</p>
                    <p className="wk-a">{c.answer}</p>
                  </div>
                </li>
              ))}
            </ul>
          </Sub>
        )}
      </>
    )
  }
  if (k === 'diary')
    return (
      <>
        <Sub title="날마다 기분">
          <ol className="wk-strip">
            {r.diary.moods.map((m, i) => (
              <li key={DAYS[i]} role="img" aria-label={`${DAYS[i]}요일, ${m ? MOOD_LABEL[m] : '일기 없음'}`}>
                {m ? <MoodIcon mood={m} /> : <span className="weekly-no-mood" aria-hidden="true" />}
                <span aria-hidden="true">{DAYS[i]}</span>
              </li>
            ))}
          </ol>
        </Sub>
        <div className="wk-stats">
          <Stat label="일기 쓴 날" now={r.diary.moods.filter(Boolean).length} was={r.diary.cmp?.[0] ?? null} unit="일" base={baseName(r)} />
          <div className="wk-stat"><span>가족 반응</span><strong>♡ {r.diary.hearts}</strong><p>댓글 {r.diary.replies}개</p></div>
        </div>
        {r.diary.trend.length > 0 && (
          <Sub title="주별 기분 좋았던 날" extra={<small className="wk-unit">일</small>}>
            <Line trend={r.diary.trend} label="주별 기분 좋았던 날" />
          </Sub>
        )}
        <Link className="wk-go" to="/"><span>가족 홈에서 일기 보기</span><FamIcon name="chevRight" /></Link>
      </>
    )
  if (k === 'news') return <News news={r.news} />
  if (k === 'album') return <Album album={r.album} hon={hon} />
  return <Mind items={r.mind.items} />
}

const NEWS_SHOWN = 3 // 시안(12/2): 소식 3개만 보이고 나머지는 펼치기

/** 가족 소식 — 들으신 수 · 주제 · 소식마다 AI 한 줄 (12/2 D129, 팀원 시안) */
function News({ news }: { news: WeeklyReport['news'] }) {
  const n = news.items.length
  if (!n) return <p>이 주에는 가족 소식이 없었어요. 내 일기를 보내면 심심이가 읽어 드려요.</p>
  const rest = news.items.slice(NEWS_SHOWN)
  const restUnheard = rest.filter((x) => !x.heard).length
  const row = (x: WeeklyReport['news']['items'][number], i: number) => (
    <li key={i}>
      <p className="wk-news-meta">
        <b>{x.who}</b><span>{md(x.date)}</span>{!x.heard && <em className="wk-unheard">아직 안 들음</em>}
      </p>
      <p>{x.text}</p>
    </li>
  )
  return (
    <>
      <p className={news.heard === n ? 'wk-heard ok' : 'wk-heard'}>
        <b>{news.heard === n ? `소식 ${n}개를 모두 들으셨어요.` : `소식 ${n}개 중 ${news.heard}개를 들으셨어요.`}</b>
        {news.heard < n && <small>아직 안 들은 소식 {n - news.heard}개</small>}
      </p>
      {news.topics.length > 0 && (
        <Sub title="이번 주 소식 주제"><div className="wk-chips">{news.topics.map((t) => <span key={t}>{t}</span>)}</div></Sub>
      )}
      <Sub title="가족이 보낸 소식">
        <ul className="wk-news">{news.items.slice(0, NEWS_SHOWN).map(row)}</ul>
        {rest.length > 0 && (
          <details className="wk-extra">
            <summary>
              <span className="wk-closed">다른 소식 {rest.length}개 펼치기{restUnheard > 0 && <small>안 들은 소식 {restUnheard}개 포함</small>}</span>
              <span className="wk-opened">다른 소식 접기</span>
            </summary>
            <ul className="wk-news">{rest.map((x, i) => row(x, i + NEWS_SHOWN))}</ul>
          </details>
        )}
      </Sub>
    </>
  )
}

const photoCount = (r: WeeklyReport) => new Set(r.album.items.map((a) => a.photo_id ?? a.title)).size

const ALBUM_CARDS = 3 // 시안(12/2): 사진 카드 3장, 나머지 사진은 [사진별 이야기 기록] 안에

/** 사진첩 — 시안 모양 (12/2 D129). 맨 위 한 문장 · 사진마다 카드(작은 사진·주제·이야기·한마디) · 사진별 기록 펼치기.
 *  글은 일요일 주간 AI 의 사진 주제가 먼저, 없으면(그 주 AI 전·실패) 그 대화의 회상 카드 요약(ai/memory_card). 둘 다 없으면 사진·횟수만 */
function Album({ album, hon }: { album: WeeklyReport['album']; hon: string }) {
  if (!album.items.length) return <p>사진첩에서 이야기한 사진이 없어요. 옛날 사진을 올려 드리면 심심이가 먼저 여쭤봐요.</p>
  // 같은 사진으로 여러 번 이야기하면 한 묶음
  const byPhoto = new Map<string, WeeklyReport['album']['items']>()
  for (const a of album.items) {
    const key = String(a.photo_id ?? a.title)
    byPhoto.set(key, [...(byPhoto.get(key) ?? []), a])
  }
  const groups = [...byPhoto.values()].map((list) => {
    const theme = album.themes.find((t) => t.photo && t.photo === list[0].photo_url)
    const said = [...list].reverse().find((a) => a.summary)?.summary ?? null
    return { list, theme, text: theme?.text ?? said }
  })
  // 주제가 있는 사진 → 요약이 있는 사진 → 나머지 순으로 카드
  const cards = [...groups].sort((a, b) => Number(!!b.theme) - Number(!!a.theme) || Number(!!b.text) - Number(!!a.text)).slice(0, ALBUM_CARDS)
  // 맨 위 문장은 코드로 — AI 한 문장은 여러 사진 이야기를 섞어서 뺌 (12/2 갤럭시 확인)
  const head = `사진 ${groups.length}장을 보며 이야기를 ${album.items.length}번 나누셨어요.`
  return (
    <>
      <p className="wk-line-big">{head}</p>
      <p className="wk-note">사진마다 나눈 이야기를 모았어요.</p>
      {cards.map(({ list, theme, text }) => (
        <article key={String(list[0].photo_id ?? list[0].title)} className="wk-theme">
          <div className="wk-theme-head">
            {list[0].photo_url
              ? <img className="wk-thumb" src={list[0].photo_url} alt="이야기한 사진" loading="lazy" />
              : <span className="wk-thumb" aria-hidden="true" />}
            <div>
              <p className="wk-sub"><span>{theme?.title ?? list[0].title}</span><small>이야기 {list.length}번</small></p>
              {theme && <small className="wk-photo-name">{list[0].title}</small>}
              {text && <p>{text}</p>}
            </div>
          </div>
          {theme?.quote && <blockquote><small>{hon}의 한마디</small>“{theme.quote}”</blockquote>}
        </article>
      ))}
      <details className="wk-extra">
        <summary><span className="wk-closed">사진별 이야기 기록 펼치기</span><span className="wk-opened">사진별 기록 접기</span></summary>
        <div className="wk-records">
          {groups.map(({ list }) => (
            <article key={String(list[0].photo_id ?? list[0].title)}>
              <b>{list[0].title}</b>
              <ul>
                {list.map((a, i) => (
                  <li key={i}>
                    <small>{md(a.date)}{a.minutes ? ` · ${a.minutes}분 이야기하셨어요` : ''}</small>
                    {a.summary && <span>{a.summary}</span>}
                  </li>
                ))}
              </ul>
            </article>
          ))}
        </div>
      </details>
    </>
  )
}

const gameTimes = (text: string) => text.replace('하셨어요', '').trim() // 서버 문구 'N번 하셨어요'

/** 내 마음 — 체크 종류별로 묶은 결과(코드 문구, AI 없음) + 기억력 놀이 횟수 (12/2 D129, 팀원 시안) */
function Mind({ items }: { items: WeeklyReport['mind']['items'] }) {
  if (!items.length) return <p>이 주에는 마음 체크나 놀이를 하지 않으셨어요.</p>
  const checks = items.filter((m) => m.name !== GAME)
  const game = items.find((m) => m.name === GAME)
  const odd = checks.filter((m) => m.level && m.level !== 'USUAL')
  const head = !checks.length ? '' : !odd.length ? '이번 주 체크는 모두 평소와 같은 결과였어요.'
    : odd.length === 1 ? `${md(odd[0].date!)} ${odd[0].name}에서 살펴볼 결과가 나왔어요.`
      : `살펴볼 결과가 ${odd.length}번 나왔어요.`
  const kinds = [...new Set(checks.map((m) => m.name))]
  return (
    <>
      {head && <p className="wk-line-big">{head}</p>}
      {kinds.map((name) => {
        const list = checks.filter((m) => m.name === name)
        return (
          <article key={name} className="wk-theme">
            <p className="wk-sub"><span><i aria-hidden="true">{list[list.length - 1].face}</i> {name}</span><small>이번 주 {list.length}번</small></p>
            <ul className="wk-flow">
              {list.map((m, i) => <li key={i}><small>{m.date ? md(m.date) : ''}</small><span>{m.text}</span></li>)}
            </ul>
          </article>
        )
      })}
      {game && <p className="wk-game"><span>기억력 놀이</span><b>이번 주 {gameTimes(game.text)} 참여</b></p>}
      {checks.length > 0 && <p className="wk-note">체크한 날의 답을 바탕으로 한 결과예요. 일기 속 기분과는 따로예요.</p>}
    </>
  )
}
