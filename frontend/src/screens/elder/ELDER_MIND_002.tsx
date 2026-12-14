/**
 * ELDER_MIND_002 — 기억력 놀이 (11/23 시안 e-memgame). 검사처럼 보이지 않게 '놀이'.
 * 12/2 팀원 실사용 '한 가지뿐' → 놀이 4가지, 끝나면 [다른 놀이 하기]. 12/3(D139) 권할 놀이·난이도는 서버 규칙
 * (GET /api/elder/memory-game) — 단계는 개수만 늘리고 어르신께 말하지 않는다(lib/moodCheck memCount):
 *   낱말 — 낱말 세 개 보기 → 잠깐 다른 이야기(답은 저장 안 함) → 여섯 개 중 세 개 고르기 (낱말은 하루마다 memSetAt)
 *   짝 맞추기 — 뒤집힌 카드 6장(그림 3쌍)을 두 장씩 뒤집어 같은 그림 찾기. 적게 뒤집을수록 점수가 높다
 *   사라진 그림 — 그림 4개를 보고 → 하나가 숨은 3개를 보고 무엇이 없어졌는지 고르기, 세 판
 *   순서 — 그림 3개가 하나씩 차례로 나오고 → 나온 순서대로 누르기
 * 점수는 어느 놀이든 0~3 으로 서버에 MEMGAME 으로 남긴다(놀이 종류·단계와 함께, 같은 날 같은 놀이 = 1줄). 결과는 늘 웃는 심심이.
 * 저장이 안 돼도 결과는 그대로 보여 준다 — 놀이라서 다시 하라고 하지 않는다.
 */
import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { api } from '../../api/client'
import type { MemGameOut, MoodCheckIn } from '../../api/types'
import { Bub } from '../../components/ElderUi'
import Sim from '../../components/Sim'
import { useLive, type ElderNavState } from '../../hooks/useElderSession'
import { say, stopSpeaking } from '../../lib/audio'
import { kCount, MEM_GAMES, memCount, memGameFor, memScore, memSetAt, pairsScore, pickPics, shuffled, type Word } from '../../lib/moodCheck'
import './ELDER_MIND_002.css'

const ASIDE = '잠깐 다른 이야기예요. 오늘 아침에는 뭘 드셨어요?'
const SHOW_MS = 1800 // 순서 놀이에서 그림 하나를 보여 주는 시간
const FLIP_BACK_MS = 1200 // 짝이 아닌 두 장을 다시 덮기까지
const RIGHT_MS = 1300 // 사라진 그림 — 맞았는지 보여 주는 시간

type Done = (score: number, title: string, sub: string) => void
type GameProps = { speed: number; level: number; onDone: Done }

/** 단계가 바뀔 때마다 그 단계의 안내를 읽는다 */
function useSay(text: string, speed: number) {
  useEffect(() => {
    void say(text, speed)
    return () => stopSpeaking()
  }, [text, speed])
}

function Pic({ w }: { w: Word }) {
  return (
    <>
      <i className="elder-face" aria-hidden="true">{w[0]}</i>
      {w[1]}
    </>
  )
}

export default function ELDER_MIND_002() {
  const nav = useNavigate()
  const { home } = (useLocation().state ?? {}) as ElderNavState
  const speed = Number(home?.settings.tts_speed) || 0.9
  const live = useLive()
  const [plan, setPlan] = useState<MemGameOut>() // 서버가 권한 놀이·놀이마다 난이도
  const [game, setGame] = useState(memGameFor)
  const [round, setRound] = useState(0) // [다른 놀이 하기]마다 놀이를 처음부터
  const [result, setResult] = useState<{ title: string; sub: string }>()
  const level = plan?.levels[game] ?? 1

  useEffect(() => {
    // 못 받으면 예전처럼 날마다 돌아가며 1단계 — 놀이라서 기다리게 하지 않는다
    const fallback: MemGameOut = { game: memGameFor(), levels: { WORDS: 1, PAIRS: 1, MISSING: 1, ORDER: 1 } }
    api<MemGameOut>('/api/elder/memory-game')
      .catch(() => fallback)
      .then((p) => {
        if (!live.current) return
        setPlan(p)
        setGame(p.game)
      })
  }, [live])

  const done: Done = (score, title, sub) => {
    const body: MoodCheckIn = { kind: 'MEMGAME', answers: [score], game, game_level: level }
    void api('/api/elder/mood-check', { body }).catch(() => {})
    setResult({ title, sub })
  }

  function other() {
    setGame((g) => MEM_GAMES[(MEM_GAMES.indexOf(g) + 1) % MEM_GAMES.length])
    setRound((r) => r + 1)
    setResult(undefined)
  }

  // 내 마음에서 왔으면 한 칸 뒤로 — 바꿔 끼우면 기록이 [내 마음, 내 마음]이 되어 뒤로 키가 안 넘어간다 (12/4)
  const toMind = () => ((window.history.state?.idx ?? 0) > 0 ? nav(-1) : nav('/elder/mind', { replace: true, state: { home } }))

  if (!plan) return <main className="elder elder--fit" aria-busy="true" />
  if (result) return <Result {...result} speed={speed} onOther={other} onMind={toMind} />
  const props = { speed, level, onDone: done }
  if (game === 'PAIRS') return <Pairs key={round} {...props} />
  if (game === 'MISSING') return <Missing key={round} {...props} />
  if (game === 'ORDER') return <Order key={round} {...props} />
  return <Words key={round} {...props} />
}

function Result({ title, sub, speed, onOther, onMind }: { title: string; sub: string; speed: number; onOther: () => void; onMind: () => void }) {
  useSay(`${title}. ${sub}`, speed)
  return (
    <main className="elder elder--fit">
      <div className="elder-grow elder-center">
        <div className="elder-halo elder-pop">
          {/* elder-sim 이 없으면 빛 번짐(.elder-halo::before)이 그림 위에 그려져 가운데가 뿌옇다 (11/24 실사용) */}
          <Sim face="thumbs" size={150} className="elder-sim" />
        </div>
        <h1>{title}</h1>
        <p className="elder-sub">{sub}</p>
      </div>
      <button type="button" className="elder-btn elder-btn--secondary" onClick={onOther}>다른 놀이 하기</button>
      <button type="button" className="elder-btn" onClick={onMind}>내 마음으로</button>
    </main>
  )
}

/** 낱말 외우기 (11/23, 1단계 셋) */
function Words({ speed, level, onDone }: GameProps) {
  const [set] = useState(() => memSetAt(level))
  const [stage, setStage] = useState<0 | 1 | 2>(0)
  const [picks, setPicks] = useState<string[]>([])
  const words = set.words.map((w) => w[1])
  const n = words.length
  useSay([`이 낱말 ${kCount(n)}를 기억해 주세요. ${words.join(', ')}.`, ASIDE, '아까 본 낱말을 골라 주세요.'][stage], speed)

  function pick(w: string) {
    setPicks((p) => (p.includes(w) ? p.filter((x) => x !== w) : p.length < n ? [...p, w] : p))
  }

  function finish() {
    const ok = picks.filter((w) => words.includes(w)).length
    onDone(memScore(ok, n), ok === n ? `${kCount(n)} 다 기억하셨어요!` : `${kCount(n)} 중 ${ok}개 기억하셨어요`, `${words.join(' · ')}였어요. 내일 또 해 봐요.`)
  }

  if (stage === 0)
    return (
      <main className="elder elder--fit">
        <h1>
          이 낱말 {kCount(n)}를
          <br />
          기억해 주세요
        </h1>
        <div className="elder-grow mem-words">
          {set.words.map(([e, w]) => (
            <span key={w}>
              <i className="elder-face" aria-hidden="true">{e}</i>
              {w}
            </span>
          ))}
        </div>
        <button type="button" className="elder-btn" onClick={() => setStage(1)}>다 외웠어요</button>
      </main>
    )

  if (stage === 1)
    return (
      <main className="elder elder--fit">
        <h1 className="elder-sr">기억력 놀이</h1>
        <Sim face="ask" size={150} className="elder-simflex" />
        <Bub text={ASIDE} speed={speed} className="elder-bub--long elder-bub--up" />
        <div className="elder-row elder-bottom">
          <button type="button" className="elder-chip mem-grow" onClick={() => setStage(2)}>밥이랑 국이요</button>
          <button type="button" className="elder-chip mem-grow" onClick={() => setStage(2)}>잘 모르겠어요</button>
        </div>
      </main>
    )

  return (
    <main className="elder elder--fit">
      <h1>
        아까 본 낱말을
        <br />
        골라 주세요
      </h1>
      <p className="elder-sub">{kCount(n)}를 눌러 주세요.</p>
      <div className="elder-grow mem-choices">
        {set.choices.map(([e, w]) => {
          const on = picks.includes(w)
          return (
            <button key={w} type="button" className={`elder-btn elder-btn--secondary${on ? ' elder-btn--on' : ''}`} aria-pressed={on} onClick={() => pick(w)}>
              <i className="elder-face" aria-hidden="true">{e}</i>
              {w}
            </button>
          )
        })}
      </div>
      <button type="button" className="elder-btn" disabled={picks.length !== n} onClick={finish}>다 골랐어요</button>
    </main>
  )
}

/** 짝 맞추기 — 카드 6장(그림 3쌍), 단계마다 한 쌍씩 더 */
function Pairs({ speed, level, onDone }: GameProps) {
  const live = useLive()
  const n = memCount(level)
  const [cards] = useState(() => {
    const pics = pickPics(n)
    return shuffled([...pics, ...pics])
  })
  const [open, setOpen] = useState<number[]>([]) // 지금 뒤집힌 카드(짝을 못 찾은 것, 2장까지)
  const [found, setFound] = useState<string[]>([])
  const [tries, setTries] = useState(0)
  useSay('같은 그림 두 장을 찾아 주세요. 카드를 눌러 뒤집어 보세요.', speed)

  function flip(i: number) {
    if (open.length === 2 || open.includes(i) || found.includes(cards[i][1])) return
    const now = [...open, i]
    setOpen(now)
    void say(cards[i][1], speed)
    if (now.length < 2) return
    const t = tries + 1
    setTries(t)
    if (cards[now[0]][1] !== cards[i][1]) {
      window.setTimeout(() => live.current && setOpen([]), FLIP_BACK_MS)
      return
    }
    const all = [...found, cards[i][1]]
    setFound(all)
    setOpen([])
    if (all.length === n)
      window.setTimeout(() => live.current && onDone(pairsScore(t, n), '짝을 다 찾으셨어요!', `${t}번 만에 찾으셨어요. 내일 또 해 봐요.`), FLIP_BACK_MS)
  }

  return (
    <main className="elder elder--fit">
      <h1>같은 그림 두 장을 찾아 주세요</h1>
      <p className="elder-sub">카드를 눌러 뒤집어 보세요.</p>
      <div className="elder-grow mem-cards">
        {cards.map((w, i) => {
          const up = open.includes(i) || found.includes(w[1])
          return (
            <button
              key={i}
              type="button"
              className={`elder-btn elder-btn--secondary mem-card${found.includes(w[1]) ? ' elder-btn--on' : ''}`}
              aria-label={up ? w[1] : `${i + 1}번 카드`}
              onClick={() => flip(i)}
            >
              {up ? <Pic w={w} /> : <span className="mem-back" aria-hidden="true">?</span>}
            </button>
          )
        })}
      </div>
    </main>
  )
}

/** 사라진 그림 찾기 — 세 판 */
const ROUNDS = 3
/** 볼 그림 4개(1단계)에서 단계마다 하나씩 더 */
function newBoard(level: number) {
  const four = pickPics(memCount(level) + 1)
  const gone = four[Math.floor(Math.random() * four.length)]
  return { four, gone, options: shuffled([gone, ...pickPics(2, four)]) }
}
function Missing({ speed, level, onDone }: GameProps) {
  const live = useLive()
  const [round, setRound] = useState(0)
  const [ok, setOk] = useState(0)
  const [board, setBoard] = useState(() => newBoard(level))
  const [stage, setStage] = useState<'look' | 'ask'>('look')
  const [answer, setAnswer] = useState<string>() // 고른 그림 — 맞았는지 잠깐 보여 준다
  useSay(stage === 'look' ? `${round + 1}번째예요. 그림 ${kCount(board.four.length)}를 잘 봐 두세요.` : '무엇이 없어졌을까요?', speed)

  function choose(w: Word) {
    if (answer) return
    const right = w[1] === board.gone[1]
    const score = ok + (right ? 1 : 0)
    setAnswer(w[1])
    setOk(score)
    void say(right ? '맞았어요!' : `${board.gone[1]}였어요.`, speed)
    window.setTimeout(() => {
      if (!live.current) return
      if (round + 1 === ROUNDS) {
        onDone(score, score === ROUNDS ? '세 번 다 찾으셨어요!' : `세 번 중 ${score}번 찾으셨어요`, '내일 또 해 봐요.')
        return
      }
      setRound(round + 1)
      setBoard(newBoard(level))
      setAnswer(undefined)
      setStage('look')
    }, RIGHT_MS)
  }

  if (stage === 'look')
    return (
      <main className="elder elder--fit">
        <h1>그림 {kCount(board.four.length)}를 잘 봐 두세요</h1>
        <p className="elder-sub">{round + 1} / {ROUNDS}</p>
        <div className="elder-grow mem-choices">
          {board.four.map((w) => (
            <span key={w[1]} className="mem-tile">
              <Pic w={w} />
            </span>
          ))}
        </div>
        <button type="button" className="elder-btn" onClick={() => setStage('ask')}>다 봤어요</button>
      </main>
    )

  return (
    <main className="elder elder--fit">
      <h1>무엇이 없어졌을까요?</h1>
      <div className="mem-left" aria-label={`남은 그림: ${board.four.filter((w) => w !== board.gone).map((w) => w[1]).join(', ')}`}>
        {board.four.map((w) => (
          <span key={w[1]} className={w === board.gone ? 'mem-gone' : undefined} aria-hidden="true">
            {w === board.gone ? '?' : w[0]}
          </span>
        ))}
      </div>
      <div className="elder-grow mem-options">
        {board.options.map((w) => {
          const mark = !answer ? '' : w[1] === board.gone[1] ? ' elder-btn--on' : w[1] === answer ? ' mem-wrong' : ''
          return (
            <button key={w[1]} type="button" className={`elder-btn elder-btn--secondary${mark}`} onClick={() => choose(w)}>
              <Pic w={w} />
            </button>
          )
        })}
      </div>
    </main>
  )
}

/** 순서 기억하기 — 그림 셋(1단계)이 하나씩 나온 뒤 그 순서대로 누르기 */
function Order({ speed, level, onDone }: GameProps) {
  const live = useLive()
  const n = memCount(level)
  const [three] = useState(() => pickPics(n))
  const [buttons] = useState(() => shuffled(three))
  const [shown, setShown] = useState(-1) // 보여 주는 그림 번호, -1 = 시작 전, 3 = 다 보여 줌
  const [taps, setTaps] = useState<string[]>([])
  const timer = useRef<number | undefined>(undefined)

  useEffect(() => {
    if (shown < 0) {
      void say(`그림 ${kCount(n)}가 하나씩 나와요. 나온 순서를 기억해 주세요.`, speed)
      timer.current = window.setTimeout(() => setShown(0), 3200)
    } else if (shown < n) {
      void say(three[shown][1], speed)
      timer.current = window.setTimeout(() => setShown(shown + 1), SHOW_MS)
    } else void say('나온 순서대로 눌러 주세요.', speed)
    return () => window.clearTimeout(timer.current)
  }, [shown, three, speed, n])
  useEffect(() => () => stopSpeaking(), [])

  function tap(w: Word) {
    if (taps.includes(w[1])) return
    const now = [...taps, w[1]]
    setTaps(now)
    if (now.length < n) return
    const ok = now.filter((x, i) => x === three[i][1]).length
    const title = ok === n ? '순서를 다 맞히셨어요!' : `${kCount(n)} 중 ${ok}개 순서를 맞히셨어요`
    const sub = `${three.map((x) => x[1]).join(', ')} 순서였어요. 내일 또 해 봐요.`
    window.setTimeout(() => live.current && onDone(memScore(ok, n), title, sub), 600)
  }

  if (shown < n)
    return (
      <main className="elder elder--fit">
        <h1>나온 순서를 기억해 주세요</h1>
        <div className="elder-grow elder-center">
          {shown >= 0 ? (
            <span key={shown} className="mem-one elder-pop">
              <i className="elder-face" aria-hidden="true">{three[shown][0]}</i>
              {three[shown][1]}
              <small>{shown + 1}번째</small>
            </span>
          ) : (
            <Sim face="curious" size={150} className="elder-sim" />
          )}
        </div>
      </main>
    )

  return (
    <main className="elder elder--fit">
      <h1>나온 순서대로 눌러 주세요</h1>
      <div className="elder-grow mem-options">
        {buttons.map((w) => {
          const n = taps.indexOf(w[1])
          return (
            <button key={w[1]} type="button" className={`elder-btn elder-btn--secondary${n >= 0 ? ' elder-btn--on' : ''}`} onClick={() => tap(w)}>
              {n >= 0 && <b className="mem-no">{n + 1}</b>}
              <Pic w={w} />
            </button>
          )
        })}
      </div>
      <button type="button" className="elder-btn elder-btn--secondary" disabled={!taps.length || taps.length === n} onClick={() => setTaps([])}>
        다시 누를게요
      </button>
    </main>
  )
}
