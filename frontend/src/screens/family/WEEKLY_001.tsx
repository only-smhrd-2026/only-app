/**
 * WEEKLY_001 — 주간 이야기 (FR-FD-007). 11/30 A안 (D123, 시안 설계자료/목업_1130_주간이야기):
 *   맨 위 '심심이 주간 보고' — 신호(코드가 정한 평소와 같아요·지켜봐요·살펴봐요) · 결론 한 줄 · 요약 · 이번 주 심심이가 한 일
 *   · 이렇게 여쭤보세요 · [전화하기][심심이가 여쭤보기]. 걱정·안전은 여기에만.
 *   아래 '하신 것' — 할머니 홈과 같은 칸 5개(심심이와 대화·일기·가족 소식·사진첩·내 마음). 줄을 누르면 그 자리에 리포트,
 *   표시가 붙은 칸(평소와 다름)은 처음부터 열려 있다. 평소와 같으면 표시 없음.
 * 숫자는 서버(services/weekly_report)가 주고 문장 조각은 여기서 붙인다. 지난 주·다음 주 넘기기는 그대로.
 * 11/30 갤럭시 실사용 ⑥: 나눈 이야기 사진은 [크게] 표시 없이 작은 그림으로(겹쳐 깨져 보였음), 대화 칸 안에 리포트로.
 */
import { useEffect, useState, type ReactNode } from 'react'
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
              {on && <div className="wk-more">{detailOf(k, data)}</div>}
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
  if (k === 'album') return r.album.items.length ? `사진 ${r.album.items.length}번 이야기` : '이번 주는 안 보셨어요'
  const checks = r.mind.items.filter((m) => m.name !== GAME).length
  const game = r.mind.items.find((m) => m.name === GAME)
  if (!checks && !game) return '이번 주는 하지 않으셨어요'
  return [checks ? `체크 ${checks}번` : '', game ? `놀이 ${game.text.replace('하셨어요', '').trim()}` : ''].filter(Boolean).join(' · ')
}

function Sub({ title, children }: { title: string; children: ReactNode }) {
  return <div><p className="wk-sub">{title}</p>{children}</div>
}

/** 비교한 앞 주 이름 — 서버는 가족방이 생긴 뒤의 앞 주를 최대 2주(WEEKLY_BASE_WEEKS)까지 견준다. trend 는 그 주들 + 이번 주 */
const baseName = (r: WeeklyReport) => (r.talk.trend.length > 2 ? '지난 2주 평균' : '지난주')

/** 지난주(또는 지난 2주 평균)와 이번 주 — 막대 두 줄 */
function Compare({ rows, was }: { rows: [string, number | null, number | null, string][]; was: string }) {
  const shown = rows.filter((row): row is [string, number, number, string] => row[1] !== null && row[2] !== null)
  if (!shown.length) return null
  return (
    <div>
      <div className="wk-cmpkey"><span>{was}</span><span>이번 주</span></div>
      <div className="wk-cmp">
        {shown.map(([name, was, now, unit]) => {
          const max = Math.max(was, now, 1)
          return (
            <div key={name}>
              <span>{name}</span>
              <div className="wk-pair">
                <i className="was" style={{ width: `${(was / max) * 100}%` }} /><span>{was}{unit}</span>
                <i className="now" style={{ width: `${(now / max) * 100}%` }} /><span className="n">{now}{unit}</span>
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}

/** 몇 주 흐름 — 막대 (이번 주 진하게). 값이 없는 주는 '–' */
function Trend({ trend, week, unit, label }: { trend: WeeklyTrend; week: string; unit: string; label: string }) {
  const max = Math.max(1, ...trend.map((t) => t.value ?? 0))
  return (
    <ol className="wk-weeks" aria-label={label}>
      {trend.map((t) => (
        <li key={t.week_start} className={t.week_start === week ? 'sel' : undefined}
          aria-label={`${md(t.week_start)} 주, ${t.value === null ? '기록 없음' : t.value + unit}`}>
          <span aria-hidden="true">{t.value ?? '–'}</span>
          <span className="bars" aria-hidden="true"><span style={{ height: `${((t.value ?? 0) / max) * 44}px` }} /></span>
          <span aria-hidden="true">{md(t.week_start)}</span>
        </li>
      ))}
    </ol>
  )
}

function detailOf(k: Area, data: WeeklyOut): ReactNode {
  const r = data.report
  if (k === 'talk') {
    const most = Math.max(1, ...r.talk.per_day)
    return (
      <>
        <Sub title="요일별 대화량">
          <ol className="wk-strip">
            {r.talk.per_day.map((n, i) => (
              <li key={DAYS[i]} aria-label={`${DAYS[i]}요일 ${n ? `${n}마디` : '이야기 없음'}`}>
                <span className="bar" aria-hidden="true"><span style={{ height: `${(n / most) * 100}%` }} /></span>
                <span aria-hidden="true">{DAYS[i]}</span>
              </li>
            ))}
          </ol>
        </Sub>
        {r.talk.cmp && (
          <Compare rows={[
            ['대화한 날', r.talk.cmp.days[0], r.talk.cmp.days[1], '일'],
            ['평균 대답 길이', r.talk.cmp.words[0], r.talk.cmp.words[1], '단어'],
          ]} was={baseName(r)} />
        )}
        {r.keywords.length > 0 && (
          <Sub title="자주 나온 이야기"><div className="wk-chips">{r.keywords.map((w) => <span key={w}>{w}</span>)}</div></Sub>
        )}
        {/* 평균 대답 길이 = 어르신이 한 번 말씀하실 때 띄어쓰기 덩어리(어절) 평균 — 가족에게는 '단어'로 (avg_words) */}
        {r.talk.trend.length > 0 && (
          <Sub title={`${r.talk.trend.length}주 · 평균 대답 길이 (단어)`}>
            <Trend trend={r.talk.trend} week={data.week_start} unit="단어" label="주마다 평균 대답 길이" />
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
        {r.diary.cmp && <Compare rows={[['일기 쓴 날', r.diary.cmp[0], r.diary.cmp[1], '일']]} was={baseName(r)} />}
        {r.diary.count > 0 && (
          <Sub title="가족 반응"><div className="wk-chips"><span>가족 ♡ {r.diary.hearts} · 댓글 {r.diary.replies}</span></div></Sub>
        )}
        {r.diary.trend.length > 0 && (
          <Sub title={`${r.diary.trend.length}주 · 기분 좋았던 날`}>
            <Trend trend={r.diary.trend} week={data.week_start} unit="일" label="주마다 기분 좋았던 날" />
          </Sub>
        )}
        <Link className="wk-go" to="/"><span>가족 홈에서 일기 보기</span><FamIcon name="chevRight" /></Link>
      </>
    )
  if (k === 'news')
    return r.news.items.length ? (
      <Sub title="가족이 올린 소식">
        <ul className="wk-list">
          {r.news.items.map((n, i) => (
            <li key={i}><span>{n.who} · {n.text}</span><small className={n.heard ? 'ok' : undefined}>{n.heard ? '들으셨어요' : '아직'}</small></li>
          ))}
        </ul>
      </Sub>
    ) : <p>이 주에는 가족 소식이 없었어요. 내 일기를 보내면 심심이가 읽어 드려요.</p>
  if (k === 'album')
    return r.album.items.length ? (
      <Sub title="이야기 나눈 사진">
        <ul className="wk-list">
          {r.album.items.map((a, i) => (
            <li key={i}><span>{a.title}</span><small>{a.minutes ? `${a.minutes}분` : ''}</small></li>
          ))}
        </ul>
      </Sub>
    ) : <p>사진첩에서 이야기한 사진이 없어요. 옛날 사진을 올려 드리면 심심이가 먼저 여쭤봐요.</p>
  return r.mind.items.length ? (
    <ul className="wk-faces">
      {r.mind.items.map((m, i) => (
        <li key={i}><i aria-hidden="true">{m.face}</i><span><b>{m.text}</b><small>{m.name}</small></span><small>{m.date ? md(m.date) : ''}</small></li>
      ))}
    </ul>
  ) : <p>이 주에는 마음 체크나 놀이를 하지 않으셨어요.</p>
}
