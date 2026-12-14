/**
 * 어르신 달력 한 주 (12/2 사용자 — 지난 가족 소식·지난 회상). 월요일부터, 2칸씩 4줄(월·화 / 수·목 / 금·토 / 일), 일요일은 맨 아래 가운데.
 * 내용이 있는 날 = 그날 사진(없으면 심심이)·2개 이상이면 수, 누름. 나머지 날은 날짜·요일 글자만(누를 수 없음).
 * 주 넘기기는 내용이 있는 주로만(prev·next 가 없으면 버튼 자리만). 모양은 elder.css 의 .fwk-*.
 */
import { useState } from 'react'
import type { DiaryOut } from '../api/types'
import Sim from './Sim'
import { kstDay } from './ElderCalendar'

const WD = ['월', '화', '수', '목', '금', '토', '일']

export type WeekDay = { date: string; pic: string | null; count: number } // date 'YYYY-MM-DD'

type Props = {
  title: string
  noun: string // '가족 소식'·'회상' — 날 칸 읽기
  week: string // 그 주 월요일 'YYYY-MM-DD'
  days: WeekDay[] // 내용이 있는 날만
  prev: string | null
  next: string | null
  onOpen: (date: string) => void
  onWeek: (week: string) => void
}

/** 'YYYY-MM-DD' 에 n 일 더하기 (한국 날짜 글자 그대로 — 시간대 없이) */
export const addDays = (day: string, n: number) => {
  const d = new Date(`${day}T00:00:00Z`)
  d.setUTCDate(d.getUTCDate() + n)
  return d.toISOString().slice(0, 10)
}
/** 그 날짜가 든 주의 월요일 */
export const mondayOf = (day: string) => addDays(day, -((new Date(`${day}T00:00:00Z`).getUTCDay() + 6) % 7))

/** 일기 목록 → 날마다 한 칸(그날 첫 그림·개수) */
export const weekDays = (diaries: DiaryOut[]): WeekDay[] => {
  const by = new Map<string, WeekDay>()
  for (const d of diaries) {
    const date = kstDay(d.posted_at)
    const x = by.get(date) ?? { date, pic: null, count: 0 }
    by.set(date, { date, pic: x.pic ?? d.illustration_url ?? null, count: x.count + 1 })
  }
  return [...by.values()]
}

const md = (day: string) => `${Number(day.slice(5, 7))}월 ${Number(day.slice(8))}일`

/** 그 주 이름 — 주 가운데(목요일)가 든 달의 몇째 주 ('12월 첫째 주') */
export function weekName(monday: string) {
  const thu = addDays(monday, 3)
  const nth = Math.ceil(Number(thu.slice(8)) / 7)
  return `${Number(thu.slice(5, 7))}월 ${['첫째', '둘째', '셋째', '넷째', '다섯째'][nth - 1]} 주`
}

export default function ElderWeek({ title, noun, week, days, prev, next, onOpen, onWeek }: Props) {
  const [today] = useState(() => kstDay(new Date().toISOString()))
  const byDay = new Map(days.map((d) => [d.date, d]))
  const last = addDays(week, 6)
  return (
    <>
      <h1>{title}</h1>
      <div className="fcal-month fwk-nav">
        {prev ? <button type="button" className="elder-btn elder-btn--secondary elder-btn--sm" onClick={() => onWeek(prev)}>◀ 지난주</button> : <span />}
        <b>
          {weekName(week)}
          <small>{md(week)} ~ {week.slice(5, 7) === last.slice(5, 7) ? `${Number(last.slice(8))}일` : md(last)}</small>
        </b>
        {next ? <button type="button" className="elder-btn elder-btn--secondary elder-btn--sm" onClick={() => onWeek(next)}>다음 주 ▶</button> : <span />}
      </div>
      <div className="fwk-grid">
        {WD.map((wd, i) => {
          const date = addDays(week, i)
          const x = byDay.get(date)
          const d = Number(date.slice(8))
          const sun = i === 6 ? ' sun' : ''
          if (!x)
            return (
              <span key={date} className={`fwk-day${sun}${date > today ? ' fut' : ''}`}>
                {d}일<small>{wd}요일</small>
              </span>
            )
          return (
            <button key={date} type="button" className={`fwk-day${sun}${x.pic ? '' : ' sim'}`} onClick={() => onOpen(date)} aria-label={`${md(date)} ${wd}요일 ${noun}${x.count > 1 ? ` ${x.count}개` : ''}`}>
              {x.pic ? <img src={x.pic} alt="" loading="lazy" /> : <Sim face="smile" size={56} />}
              <span className="fwk-num">{d}일 {wd}</span>
              {date === today && <span className="fwk-today">오늘</span>}
              {x.count > 1 && <span className="fcal-cnt fwk-cnt">{x.count}</span>}
            </button>
          )
        })}
      </div>
    </>
  )
}
