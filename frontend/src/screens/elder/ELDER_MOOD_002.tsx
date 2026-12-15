/**
 * ELDER_MOOD_002 — 마음 체크 (D56·D66 → 11/23 시안 e-mood). 체크 4가지(기분 PHQ-9·UCLA-3·GAD-7·SMCQ) 공통 화면.
 * 종류는 앞 화면이 넘긴 state.kind(홈 초대·ELDER_MIND_001) 또는 주소 ?kind=, 없으면 기분(PHQ-9). 문항·보기 글은 lib/moodCheck.ts 한 곳.
 *
 * 한 번에 한 문항: 위에 진행 점 + [그만할래요], 질문 상자(세 줄로 나눔, 누르면 다시 읽음), 아래 보기(원래 칸 수 그대로, 앞에 점 0~3개).
 *   - 문항이 뜬 뒤 첫 0.8초 누름은 무시(두 번 눌림), 고른 답은 0.7초 보여 준 뒤 다음 문항으로(안 눌린 줄 알고 또 누르지 않게) — D51 ⑥.
 *   - 갤럭시 뒤로 키 = 앞 질문: 문항마다 방문 기록(history state 의 q)을 하나씩 쌓아서, 뒤로 키가 앞 문항으로 돌아간다.
 *   - [그만할래요]·도중에 나가면 저장하지 않는다(다음에 홈에서 다시 권한다).
 * 끝: 서버가 준 얼굴·제목·덧붙임만(점수 없음, NFR-DE-003) + [내 마음으로]·[홈으로]. 끝난 뒤 뒤로 키 = 홈(끝난 흐름을 다시 시작하지 않게).
 * PHQ-9 9번이 0 보다 크면 서버가 가족에게 급한 알림을 보내지만, 화면·소리는 알렸다고 말하지 않는다(서버 say = 위로 한마디).
 * 12/3 사용자: 9번에 0 보다 큰 답을 고르시면 한 번 더 여쭌다([네, 있었어요] = 보냄 · [잘못 눌렀어요] = 9번 다시) — 잘못 눌러 급한 알림이 가지 않게.
 * 그때(help_call) 끝 화면에 109(자살예방 상담전화, 24시간) 안내와 [109 에 전화하기] (11/25 사용자 — D82 '상담 전화 버튼 없음'을 바꿈).
 */
import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { api, ApiError } from '../../api/client'
import type { MoodCheckIn, MoodCheckSavedOut, MoodKind } from '../../api/types'
import { Bub, IC } from '../../components/ElderUi'
import Sim, { type SimFace } from '../../components/Sim'
import { useLive, type ElderNavState } from '../../hooks/useElderSession'
import { say, stopSpeaking } from '../../lib/audio'
import { CHECKS, checkKind, ordinal } from '../../lib/moodCheck'
import './ELDER_MOOD_002.css'

const READY_MS = 800 // 문항이 뜬 뒤 이만큼은 답이 안 눌린다
const PICKED_MS = 700 // 고른 답을 보여 주는 시간
const THANKS = '말씀해 주셔서 고마워요.'
const ACTIVITY_LABELS = {
  CHAT: '심심이랑 수다 떨기',
  FEELINGS: '심심이랑 마음 이야기',
  MEMORIES: '편안한 추억 이야기',
  ALBUM: '사진 보며 이야기',
}
const SURE = '그런 생각이 드신 날이 정말 있으셨어요?'
// 결과 얼굴 — 서버가 준 이모지를 심심이 그림으로 (12/2 팀원 실사용: 110px 이모지가 갤럭시에서 흐림). 평소 웃음·조금 편안·힘듦 걱정
const SIM_OF: Record<string, SimFace> = { '😊': 'joy', '😐': 'smile' }
const simOf = (face: string): SimFace => SIM_OF[face] ?? 'ask'
// 기억력(SMCQ)은 [네]가 위 (12/2 팀원 실사용). 보내는 값(아니요 0·네 1)은 그대로, 보이는 순서만
const SHOW_ORDER: Partial<Record<string, number[]>> = { SMCQ: [1, 0] }

// 끝낸 체크의 run — 끝 화면에서 수다 떨기 등으로 갔다가 뒤로 키로 돌아오면 1번 문항부터 다시 뜨지 않게 내 마음으로 (12/4)
const DONE_KEY = 'mood-check-done'

// run = 이번 체크 한 번의 표, start = 첫 문항 기록의 history idx (나갈 때 문항 기록을 한꺼번에 되돌리려고)
type MoodNavState = ElderNavState & { kind?: MoodKind; q?: number; run?: string; start?: number }

export default function ELDER_MOOD_002() {
  const nav = useNavigate()
  const loc = useLocation()
  const [params] = useSearchParams()
  const st = (loc.state ?? {}) as MoodNavState
  const [kind] = useState(() => checkKind(st.kind ?? params.get('kind')))
  const [home] = useState(st.home)
  const check = CHECKS[kind]
  const n = check.items.length
  const speed = Number(home?.settings.tts_speed) || 0.9
  const live = useLive()
  const q = st.q ?? 0 // 지금 문항 번호 — 방문 기록에 있어서 뒤로 키가 줄인다
  const [run] = useState(() => st.run ?? String(Date.now()))
  const [start] = useState(() => st.start ?? (window.history.state?.idx ?? 0) - q)
  const [answers, setAnswers] = useState<number[]>([])
  const k = Math.min(q, answers.length, n - 1) // 새로고침으로 답이 비었으면 앞에서부터
  const [picked, setPicked] = useState<{ k: number; v: number }>()
  const [step, setStep] = useState<'asking' | 'sure' | 'saving' | 'failed' | 'done'>('asking')
  const [result, setResult] = useState<MoodCheckSavedOut>()
  const [error, setError] = useState<string>()
  const readyAt = useRef(0)
  const pickTimer = useRef<number | undefined>(undefined)
  const endQ = useRef(-1) // 다 답했을 때의 q — 그 뒤 뒤로 키가 오면 홈으로
  const item = check.items[k]

  /**
   * 체크에서 나가기 — 문항마다 쌓은 기록을 한꺼번에 되돌린다 (12/4 사용자: 끝나고 뒤로 키가 1번 문항으로 돌아가 안 넘어감).
   * 내 마음 = 체크를 연 화면(첫 문항 바로 앞 기록), 홈 = 기록 맨 처음(어르신 앱은 홈에서 열린다).
   * 돌아간 곳이 그 화면이 아니면(바로 열었음·알림) 그 자리를 바꿔 끼운다.
   */
  function leave(to: '/elder' | '/elder/mind') {
    stopSpeaking()
    const idx = window.history.state?.idx ?? 0
    const steps = to === '/elder' ? idx : idx - start + 1
    if (steps < 1 || steps > idx) return nav(to, { replace: true, state: { home } })
    const fix = () => window.location.pathname !== to && nav(to, { replace: true, state: { home } })
    window.addEventListener('popstate', fix, { once: true })
    nav(-steps)
  }

  useEffect(() => {
    // 끝낸 체크 기록으로 뒤로 키가 돌아왔으면(끝 화면 → 수다 떨기 → 뒤로) 다시 시작하지 않고 내 마음으로
    if (sessionStorage.getItem(DONE_KEY) === run) {
      leave('/elder/mind')
      return
    }
    // 첫 기록에 run·start 를 적어 둔다. 새로고침으로 답을 잃었는데 기록이 중간 문항이면 첫 문항으로(뒤로 키가 엉뚱한 문항으로 가지 않게)
    if (!st.run || (q > 0 && answers.length === 0)) nav(loc.pathname + loc.search, { replace: true, state: { ...st, run, start, q: 0 } })
    // 처음 한 번만
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // 문항을 읽는다: '세 번째 질문이에요.' 다음 질문. 읽는 중에 답하면 끊긴다
  useEffect(() => {
    if (step !== 'asking') return
    readyAt.current = Date.now() + READY_MS
    let on = true
    void say(ordinal(k), speed).then((ok) => on && ok && say(item, speed))
    return () => {
      on = false
      stopSpeaking()
    }
  }, [k, item, step, speed])

  // 뒤로 키: 고르는 중이던 답은 버린다. 다 답한 뒤면 홈으로
  useEffect(() => {
    window.clearTimeout(pickTimer.current)
    setPicked(undefined)
    if (step === 'sure') return // 9번 다시 여쭙는 중 — 아직 다 답한 게 아니다
    if (step !== 'asking' && endQ.current !== q) leave('/elder')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q, step])

  // 다시 여쭙는 중에 뒤로 키 — 앞 문항으로
  useEffect(() => setStep((s) => (s === 'sure' ? 'asking' : s)), [q])

  useEffect(() => () => window.clearTimeout(pickTimer.current), [])

  useEffect(() => {
    if (step !== 'sure') return
    void say(SURE, speed)
    return () => stopSpeaking()
  }, [step, speed])

  useEffect(() => {
    if (step !== 'done' || !result) return
    const comfort = result.say ?? `${THANKS} ${result.title}. ${result.sub}`.trim()
    const activity = !result.help_call && result.activity
    void say(activity ? `${comfort} 원하시면 ${ACTIVITY_LABELS[activity]} 버튼을 눌러 주세요.` : comfort, speed)
    return () => stopSpeaking()
  }, [step, result, speed])

  async function save(all: number[]) {
    setStep('saving')
    setError(undefined)
    try {
      const body: MoodCheckIn = { kind, answers: all }
      const saved = await api<MoodCheckSavedOut>('/api/elder/mood-check', { body })
      sessionStorage.setItem(DONE_KEY, run)
      if (!live.current) return
      setResult(saved)
      setStep('done')
    } catch (e) {
      if (!live.current) return
      const text = e instanceof ApiError ? e.message : '연결이 잠깐 끊겼어요. 다시 해 주세요.'
      setError(text)
      setStep('failed')
      void say(text, speed)
    }
  }

  function answer(v: number) {
    if (step !== 'asking' || picked || Date.now() < readyAt.current) return
    stopSpeaking()
    setPicked({ k, v })
    const next = [...answers.slice(0, k), v]
    pickTimer.current = window.setTimeout(() => {
      if (!live.current) return
      setPicked(undefined)
      setAnswers(next)
      if (next.length === n && kind === 'PHQ9' && v > 0) setStep('sure')
      else if (next.length === n) {
        endQ.current = q
        void save(next)
      } else nav(loc.pathname + loc.search, { state: { ...st, run, start, q: k + 1 } })
    }, PICKED_MS)
  }

  const toMind = () => leave('/elder/mind')
  const toHome = () => leave('/elder')

  if (step === 'done' && result) {
    const activity = result.help_call ? null : result.activity
    return (
      <main className={`elder elder--fit${activity ? " mood-with-activity" : ""}`}>
        <div className="elder-grow elder-center">
          <Sim face={simOf(result.face)} size={150} className="elder-sim mood-face" />
          <h1>{result.title}</h1>
          {result.sub && <p className="elder-sub">{result.sub}</p>}
          <p className="elder-sub">
            {result.help_call ? '힘드실 땐 109 에 전화하시면 언제든 이야기를 들어 드려요.' : THANKS}
          </p>
        </div>
        {result.help_call && (
          <a className="elder-btn mood-call" href="tel:109">
            <span className="elder-dot">{IC.phone}</span>109 에 전화하기
          </a>
        )}
        {activity && result.activity_offer && (
          <button type="button" className="elder-btn" onClick={() => {
            stopSpeaking()
            nav(activity === 'ALBUM' ? '/elder/album' : '/elder/chat', {
              state: { home, activityOffer: result.activity_offer },
            })
          }}>{ACTIVITY_LABELS[activity]}</button>
        )}
        <button type="button" className={`elder-btn${(result.help_call || activity) ? ' elder-btn--secondary' : ''}${activity ? ' mood-return' : ''}`} onClick={toMind}>내 마음으로</button>
        <button type="button" className={`elder-btn elder-btn--secondary${activity ? ' mood-return' : ''}`} onClick={toHome}>홈으로</button>
      </main>
    )
  }

  if (step === 'sure')
    return (
      <main className="elder elder--fit">
        <Sim face="ask" size={150} className="elder-simflex" />
        <Bub text={SURE} speed={speed} className="elder-bub--up" />
        <div className="elder-answers">
          <button type="button" className="elder-chip" onClick={() => ((endQ.current = q), void save(answers))}>네, 있었어요</button>
          <button type="button" className="elder-chip" onClick={() => setStep('asking')}>잘못 눌렀어요</button>
        </div>
      </main>
    )

  if (step !== 'asking')
    return (
      <main className="elder elder--fit">
        <p className="elder-text" role={error ? 'alert' : 'status'}>{error ?? '잠시만요…'}</p>
        {step === 'failed' && (
          <>
            <button type="button" className="elder-btn elder-bottom" onClick={() => void save(answers)}>다시 보내기</button>
            <button type="button" className="elder-btn elder-btn--secondary" onClick={toHome}>홈으로</button>
          </>
        )}
      </main>
    )

  const shown = picked?.k === k ? picked.v : undefined
  return (
    <main className="elder elder--fit">
      <h1 className="elder-sr">{check.name}</h1>
      <div className="mood-top">
        <div className="elder-steps" role="img" aria-label={`${n}가지 가운데 ${k + 1}번째`}>
          {check.items.map((_, i) => <i key={i} className={i <= k ? 'on' : undefined} />)}
        </div>
        <button type="button" className="elder-btn elder-btn--secondary elder-btn--sm" onClick={toHome}>그만할래요</button>
      </div>
      <QuestionCard text={item} speed={speed} />
      <div className="elder-answers">
        {(SHOW_ORDER[kind] ?? check.answers.map((_, v) => v)).map((v) => [check.answers[v], v] as const).map(([label, v]) => (
          <button
            key={label}
            type="button"
            className={`elder-chip${check.answers.length > 2 ? ' mood-ans' : ''}${shown === v ? ' elder-btn--on' : ''}`}
            aria-pressed={shown === v}
            onClick={() => answer(v)}
          >
            {check.answers.length > 2 && (
              <span className="mood-meter" aria-hidden="true">
                {check.answers.slice(1).map((_, d) => <i key={d} className={d < v ? 'on' : undefined} />)}
              </span>
            )}
            {label}
          </button>
        ))}
      </div>
      <p className="elder-sr" aria-live="polite">{shown !== undefined ? `${check.answers[shown]}, 골랐어요` : ''}</p>
    </main>
  )
}

/**
 * 12/15 질문 상자 — 원래 문장을 '지난 2주 동안 / 무엇 / 얼마나' 세 줄로만 나눈다(글은 그대로, 척도 뜻 유지).
 * 이 꼴이 아닌 문항(기억력 SMCQ)은 통째로 크게. 누르면 문장 전체를 다시 읽는다(Bub 과 같은 동작).
 */
const SPLIT = /^(지난 2주 동안|요즘) (.+) (얼마나 있었어요\?|얼마나 있어요\?)$/

function QuestionCard({ text, speed }: { text: string; speed: number }) {
  const [on, setOn] = useState(false)
  const [, when, what, how] = SPLIT.exec(text) ?? [text, '', text, '']
  const dot = <span className="elder-spk-dot" aria-hidden="true">{IC.spk}</span> // 소리 점은 마지막 줄 끝에
  return (
    <button
      type="button"
      className={`mood-q${on ? ' elder-speaking' : ''}`}
      onClick={() => {
        setOn(true)
        void say(text, speed).finally(() => setOn(false))
      }}
    >
      {when && <span className="mood-q-when">{when}</span>}
      {/* 문항 길이에 따라 글자 3단계 — 가장 긴 문항(53자)도 갤럭시 한 화면에 보기 4개와 같이 들어가게 */}
      <span className={`mood-q-what${what.length > 40 ? ' long' : what.length > 24 ? ' mid' : ''}`}>
        {what}
        {!how && dot}
      </span>
      {how && (
        <span className="mood-q-how">
          {how}
          {dot}
        </span>
      )}
    </button>
  )
}
