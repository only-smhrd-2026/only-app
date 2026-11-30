/**
 * 아래 창(.fam-sheet)이 열려 있을 때 폰의 뒤로 키 → 창만 닫기 (11/30 갤럭시 실사용 ①).
 * 열 때 같은 주소로 기록 한 칸을 쌓고, 뒤로 키가 그 칸을 빼면 close. 버튼·바깥 누르기로 닫으면 쌓은 칸을 직접 뺀다.
 * StrictMode 의 열기→닫기→열기, 창 A 닫고 바로 창 B 열기에서도 칸이 하나만 남게 열린 창 수를 세고 한 틱 뒤에 정리한다.
 */
import { useEffect, useRef } from 'react'

let openCount = 0

/**
 * 창 안에서 다른 화면으로 갈 때 — 쌓은 칸을 먼저 빼고(창이 닫힘) 그다음 간다.
 * 그냥 가면 빈 칸이 기록에 남아 그 화면에서 뒤로 키를 한 번 더 눌러야 한다.
 */
export function leaveSheet(go: () => void) {
  if (!window.history.state?.sheet) return go()
  window.addEventListener('popstate', () => go(), { once: true })
  window.history.back()
}

export function useBackClose(open: boolean, close: () => void) {
  const closeRef = useRef(close)
  useEffect(() => {
    closeRef.current = close
  })
  useEffect(() => {
    if (!open) return
    openCount += 1
    // react-router 의 idx 는 그대로 둔다 — SubFrame 의 ← 가 이 값으로 갈 곳을 정한다
    if (!window.history.state?.sheet) window.history.pushState({ ...window.history.state, sheet: 1 }, '')
    const onPop = () => closeRef.current()
    window.addEventListener('popstate', onPop)
    return () => {
      openCount -= 1
      window.removeEventListener('popstate', onPop)
      // 창 안 버튼이 다른 화면으로 보냈으면 맨 위 칸에 표시가 없다 — 그때는 빼지 않는다
      setTimeout(() => {
        if (openCount === 0 && window.history.state?.sheet) window.history.back()
      })
    }
  }, [open])
}
