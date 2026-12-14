/**
 * 내 마음 맨 위 — 심심이가 본 이번 주 (12/3, D139). GET /api/elder/weekly-note 를 그대로 그린다.
 * 말풍선 = 요즘 상태 + 다음 주 약속. 그 아래 준비한 도움 하나(까닭 한 줄), 그 아래 이야기 줄.
 * 말하는 이 = 심심이 1인칭. 문장은 서버가 정한 틀(지어내는 말 없음). 단계 이름·색은 쓰지 않는다.
 */
import { useNavigate } from 'react-router-dom'
import type { WeeklyNoteOut } from '../../api/types'
import { Bub, IC } from '../../components/ElderUi'
import Sim from '../../components/Sim'

const ROW_ICON = { chat: IC.chat, talk: IC.chat, redo: IC.redo }
const md = (d: string) => `${Number(d.slice(5, 7))}월 ${Number(d.slice(8, 10))}일`

export default function MindNote({ note, speed }: { note: WeeklyNoteOut; speed: number }) {
  const nav = useNavigate()
  const end = note.week_start.slice(5, 7) === note.week_end.slice(5, 7) ? `${Number(note.week_end.slice(8, 10))}일` : md(note.week_end)
  return (
    <section className="mnote" aria-labelledby="mnote-h">
      <div className="mnote-head">
        <div className="mnote-title">
          <h2 id="mnote-h">심심이가 본 이번 주</h2>
          <span className="elder-sub">{md(note.week_start)}~{end}</span>
        </div>
        <Sim face={note.face} size={64} className="elder-sim" />
      </div>
      <Bub text={note.plan ? `${note.state} ${note.plan}` : note.state} speed={speed} className="elder-bub--up mnote-state" />
      {note.recs.map((r) => (
        <button key={r.kind} type="button" className="elder-btn elder-btn--wide mnote-help" onClick={() => nav(r.to)}>
          <span className="mind-tl">
            {r.label}
            <small>{r.why}</small>
          </span>
          <span className="elder-go">{IC.next}</span>
        </button>
      ))}
      {note.rows.length > 0 && (
        <ol className="mnote-rows">
          {note.rows.map((r) => (
            <li key={r.text}>
              <span className="elder-lead" aria-hidden="true">{ROW_ICON[r.kind]}</span>
              <span>{r.text}</span>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}
