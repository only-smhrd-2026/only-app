/**
 * ELDER_DIARY_004 — 지난 일기 (D60, FR-DI-004). 일기 쓰기 화면(ELDER_DIARY_001)의 [지난 일기]에서 온다.
 * 11/27 팀 회의: 목록 대신 달력(가족 소식 달력과 같은 components/ElderCalendar, 크게) — 일기 쓴 날 = 그날 그림 칸.
 * 날을 누르면 화면 가득 크게 보여 주고 읽어 준다. 크게 본 화면은 왼쪽 위 [‹ 뒤로]나 폰의 뒤로 키로 닫힌다(<dialog>),
 * 아래 [◀ 전 일기][다음 일기 ▶]로 넘긴다. 글 상자를 누르면 다시 읽는다. 회상 질문은 없다.
 * 12/3 사용자: 한 달 → 한 주(월~일, components/ElderWeek — 지난 가족 소식·지난 회상과 같게).
 * 주는 받은 목록(최근 ELDER_DIARY_LIST_LIMIT 개)에서 일기가 있는 주로만 넘긴다.
 */
import { useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { MOOD_LABEL, type DiaryListOut, type DiaryOut } from '../../api/types'
import ElderPhoto from '../../components/ElderPhoto'
import { kstDay } from '../../components/ElderCalendar'
import ElderWeek, { mondayOf, weekDays } from '../../components/ElderWeek'
import { ElderCoverBack, ElderStop, openCover } from '../../components/ElderUi'
import MoodIcon from '../../components/MoodIcon'
import type { ElderNavState } from '../../hooks/useElderSession'
import { useFetch } from '../../hooks/useFetch'
import { playVoice, speak, stopSpeaking } from '../../lib/audio'
import { DiaryPaper } from './ELDER_DIARY_003'
import './ELDER_DIARY_004.css'

const GUIDE = '지난 일기예요. 그림이 있는 날을 누르면 읽어 드려요.'
const EMPTY = '아직 쓴 일기가 없어요.'
const KIND_WORD: Record<string, string> = { HEART: '하트', SMILE: '웃음', CLAP: '박수' }
/** 가족이 이 일기에 보낸 것 — '큰딸 · 하트', '손주 · ‘보고 싶어요’' (11/24 실사용: 가족 소식에서 한 번 듣고 나면 다시 볼 곳이 없었다) */
const familyLines = (d: DiaryOut) =>
  d.reactions
    .filter((r) => r.by === 'FAMILY' && (r.kind === 'REPLY' ? r.text || r.audio_url : KIND_WORD[r.kind]))
    .map((r) => `${r.name ?? '가족'} · ${r.kind !== 'REPLY' ? KIND_WORD[r.kind] : r.audio_url ? '목소리 답장' : `‘${r.text}’`}`)
const day = (iso: string) => new Date(iso).toLocaleDateString('ko-KR', { month: 'long', day: 'numeric', weekday: 'long' })
const EMOJI: Record<string, string> = { HEART: '❤️', SMILE: '😊', CLAP: '👏' } // 가족 홈(HOME_001 REACTS)과 같은 그림

/** 가족이 보낸 마음 — 이모지는 그림 줄로 모으고, 한마디는 말풍선으로 따로 (11/24 실사용: '딸 · 하트' 글자만 보여 구분이 안 됐다) */
function FamilyMarks({ d }: { d: DiaryOut }) {
  const fam = d.reactions.filter((r) => r.by === 'FAMILY')
  const marks = fam.filter((r) => EMOJI[r.kind])
  const replies = fam.filter((r) => r.kind === 'REPLY' && (r.text || r.audio_url))
  return (
    <div className="elder-past-fam" aria-label="가족이 보낸 마음">
      {marks.length > 0 && (
        <p className="elder-past-marks">
          {marks.map((r) => (
            <span key={`${r.user_id}${r.kind}`}>
              <i aria-hidden="true">{EMOJI[r.kind]}</i>
              {r.name ?? '가족'}
            </span>
          ))}
        </p>
      )}
      {replies.map((r) => (
        <p key={`${r.user_id}-${r.at}`} className="elder-past-reply">
          <b>{r.name ?? '가족'}</b>
          {/* 가족 목소리 답장 (D99) — 누르면 그 목소리를 다시 틀어 드린다 */}
          {r.audio_url && (
            <button type="button" className="elder-chip elder-past-play" onClick={() => void playVoice(r.audio_url!)}>
              ▶ 목소리 듣기{r.audio_sec ? ` ${r.audio_sec}초` : ''}
            </button>
          )}
          {r.text}
        </p>
      ))}
    </div>
  )
}

export default function ELDER_DIARY_004() {
  // openId: 가족 소식의 '가족이 일기를 읽었어요' 칸을 누르면 그 일기를 바로 크게 연다 (11/25 실사용)
  const { home, openId } = (useLocation().state ?? {}) as ElderNavState & { openId?: number }
  const speed = Number(home?.settings.tts_speed) || 0.9
  const { data, error, loading, reload } = useFetch<DiaryListOut>('/api/elder/diaries')
  const [open, setOpen] = useState<DiaryOut>()
  const view = useRef<HTMLDialogElement>(null)
  const count = data?.diaries.length
  const all = data?.diaries ?? [] // 새것 먼저
  const weekOf = (d: DiaryOut) => mondayOf(kstDay(d.posted_at))
  const weeks = [...new Set(all.map(weekOf))] // 새 주 먼저
  const [week, setWeek] = useState<string>()
  const shown = week ?? weeks[0] ?? mondayOf(kstDay(new Date().toISOString()))
  const wi = weeks.indexOf(shown)
  const inWeek = all.filter((d) => weekOf(d) === shown)
  const at = open ? all.findIndex((d) => d.diary_id === open.diary_id) : -1
  const errorMessage = error?.code === 'DEVICE_REQUIRED' ? '가족이 보낸 연결 링크를 먼저 열어 주세요.' : error?.message

  // 안내는 소리로도. 떠나면 멈춘다
  useEffect(() => {
    const message = errorMessage ?? (count === undefined ? undefined : count ? (openId ? undefined : GUIDE) : EMPTY)
    if (!message) return
    void speak(message, speed)
    return () => stopSpeaking()
  }, [count, errorMessage, speed, openId])

  const read = (d: DiaryOut) => {
    const lines = familyLines(d)
    const fam = lines.length ? ` 가족이 보낸 마음이에요. ${lines.map((l) => l.replace(' · ', ', ')).join('. ')}.` : ''
    void speak(`${day(d.posted_at)} 일기예요. ${d.body} 그날 기분은 ${MOOD_LABEL[d.mood]}.${fam}`, speed)
  }

  function show(d: DiaryOut) {
    setOpen(d)
    setWeek(weekOf(d)) // 넘기다 다른 주로 가면 뒤의 달력도 그 주로
    openCover(view.current)
    read(d)
  }

  const opened = useRef(false)
  useEffect(() => {
    const d = openId ? data?.diaries.find((x) => x.diary_id === openId) : undefined
    if (!d || opened.current) return
    opened.current = true
    show(d)
    // 목록을 받은 뒤 한 번만
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, openId])

  return (
    <main className="elder elder--fit elder-past">
      {loading ? (
        <p className="elder-text" role="status">잠시만요…</p>
      ) : error ? (
        <ElderStop text={errorMessage} onRetry={error.code !== 'DEVICE_REQUIRED' ? reload : undefined} />
      ) : (
        <>
          <ElderWeek title="지난 일기" noun="일기" week={shown} days={weekDays(inWeek)} prev={weeks[wi + 1] ?? null}
            next={wi > 0 ? weeks[wi - 1] : null} onWeek={setWeek}
            onOpen={(date) => show(inWeek.findLast((d) => kstDay(d.posted_at) === date)!)} />
          {!all.length && <p className="elder-sub">{EMPTY}</p>}
        </>
      )}
      <dialog
        ref={view}
        tabIndex={-1}
        className="elder-cover elder-cover--backed elder-past-view"
        aria-label="일기 크게 보기"
        onClose={(e) => {
          // 안에 든 사진 크게 보기(ElderPhoto 의 dialog)가 닫힐 때도 이 이벤트가 올라온다 — 이 창이 닫힐 때만 비운다
          if (e.target !== e.currentTarget) return
          stopSpeaking()
          setOpen(undefined)
        }}
      >
        <ElderCoverBack onClick={() => view.current?.close()} />
        {open && (
          <>
            <h1>{day(open.posted_at)}</h1>
            {open.illustration_url ? (
              <ElderPhoto src={open.illustration_url} alt={open.illustration_type === 'PHOTO' ? '일기 사진' : '그림일기 그림'} />
            ) : (
              <div className="elder-photo-box elder-photo-box--grow elder-mood-pic"><MoodIcon mood={open.mood} /></div>
            )}
            <DiaryPaper key={open.diary_id} body={open.body} onRead={() => read(open)} />
            <p className="elder-moodline"><MoodIcon mood={open.mood} />그날 기분 · {MOOD_LABEL[open.mood]}</p>
            {familyLines(open).length > 0 && <FamilyMarks d={open} />}
            {/* 왼쪽 = 예전 일기 (가족 소식 크게 보기와 같은 방향) */}
            <div className="elder-pager">
              <button type="button" className="elder-btn elder-btn--secondary elder-btn--sm" disabled={at >= all.length - 1} onClick={() => show(all[at + 1])}>◀ 전 일기</button>
              <button type="button" className="elder-btn elder-btn--secondary elder-btn--sm" disabled={at <= 0} onClick={() => show(all[at - 1])}>다음 일기 ▶</button>
            </div>
          </>
        )}
      </dialog>
    </main>
  )
}
