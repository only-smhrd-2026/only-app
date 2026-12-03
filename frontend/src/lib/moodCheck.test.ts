import { afterEach, expect, it, vi } from 'vitest'
import { CHECKS, checkKind, MEM_SETS, memCount, memScore, memSetAt, memSetFor, MOOD_ANSWERS, MOOD_ITEMS, ordinal, pairsScore } from './moodCheck'

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

it('has eight mood questions and four answers', () => {
  expect(MOOD_ITEMS).toHaveLength(8)
  expect(MOOD_ANSWERS).toHaveLength(4)
})

it('keeps each scale at its own item and answer count', () => {
  const shape = Object.fromEntries(Object.entries(CHECKS).map(([k, c]) => [k, [c.items.length, c.answers.length]]))
  expect(shape).toEqual({ PHQ9: [9, 4], UCLA3: [3, 3], GAD7: [7, 4], SMCQ: [14, 2] }) // 기분 = PHQ-9 하나 (11/25)
  expect(CHECKS.PHQ9.items.slice(0, 8)).toEqual([...MOOD_ITEMS]) // PHQ-9 = PHQ-8 + 9번
})

it('reads the check kind from the address, PHQ9 by default', () => {
  expect(checkKind('GAD7')).toBe('GAD7')
  expect(checkKind(null)).toBe('PHQ9')
  expect(checkKind('MEMGAME')).toBe('PHQ9')
  expect(checkKind('toString')).toBe('PHQ9')
  expect(checkKind('PHQ8')).toBe('PHQ9') // 없앤 칸
  expect(ordinal(0)).toBe('첫 번째 질문이에요.')
  expect(ordinal(13)).toBe('열네 번째 질문이에요.')
})

it('changes memory game words every Korean day', () => {
  for (const s of MEM_SETS) {
    expect(s.words).toHaveLength(3)
    expect(s.choices).toHaveLength(6)
    for (const w of s.words) expect(s.choices.filter((c) => c[1] === w[1])).toHaveLength(1)
  }
  const d1 = memSetFor(Date.parse('2026-11-23T14:59:00Z')) // 11/23 23:59 KST
  expect(memSetFor(Date.parse('2026-11-22T15:00:00Z'))).toBe(d1) // 11/23 00:00 KST
  expect(memSetFor(Date.parse('2026-11-23T15:00:00Z'))).not.toBe(d1) // 11/24 00:00 KST
})

it('기억력 놀이 단계 — 1단계는 12/2 그대로, 다 맞혀야 3 (D139)', () => {
  expect([1, 2, 3].map(memCount)).toEqual([3, 4, 5])
  expect(pairsScore(4)).toBe(3) // 3쌍은 예전 점수 그대로
  expect(pairsScore(9)).toBe(0)
  expect(pairsScore(7, 5)).toBe(3) // 짝이 많으면 여유를 더 준다
  expect([memScore(5, 5), memScore(4, 5), memScore(3, 4), memScore(3, 3)]).toEqual([3, 2, 2, 3])
  const now = Date.UTC(2026, 11, 3)
  expect(memSetAt(1, now)).toBe(memSetFor(now))
  for (const level of [2, 3]) {
    const set = memSetAt(level, now)
    expect(set.words).toHaveLength(memCount(level))
    expect(set.choices).toHaveLength(8)
    expect(set.words.every((w) => set.choices.some((c) => c[1] === w[1]))).toBe(true)
  }
})
