import { describe, expect, it } from 'vitest'
import type { EvalRun } from '#shared/types/api'
import { errorMessage } from '~/utils/errors'
import { formatCost, formatDateTime, formatSeconds, humanize, percentage } from '~/utils/format'
import { pageNumber } from '~/utils/pages'
import { safePath } from '~/utils/redirect'
import { trendRuns } from '~/utils/trend'
import { isOurOwnPage } from '../../server/utils/origin'

const run = (minute: number, total: number) =>
  ({ name: `${minute}`, created_at: `2026-12-21T10:${minute}:00Z`, cases: { passed: 1, total } }) as EvalRun

describe('trendRuns', () => {
  it('leaves out trials and puts the oldest first', () => {
    const runs = [run(50, 62), run(40, 5), run(30, 52), run(20, 15), run(11, 37), run(10, 3)]

    expect(trendRuns(runs).map(({ cases }) => cases.total)).toEqual([37, 52, 62])
  })

  it('keeps a repeat with the same number of cases', () => {
    expect(trendRuns([run(10, 5), run(20, 5)])).toHaveLength(2)
    expect(trendRuns([])).toEqual([])
  })
})

describe('safePath', () => {
  it.each([
    ['/drafts/1?x=y', '/drafts/1?x=y'],
    ['https://evil.example', '/'],
    ['//evil.example', '/'],
    ['/\\evil.example', '/'],
    [undefined, '/'],
    [['/a', '/b'], '/'],
  ])('turns %j into %s', (value, expected) => expect(safePath(value)).toBe(expected))
})

describe('isOurOwnPage', () => {
  it.each([
    ['http://127.0.0.1:3000', true],
    ['https://127.0.0.1:3000', true],
    ['http://127.0.0.1:3001', false],
    ['https://evil.example', false],
    ['null', false],
    [undefined, false],
  ])('%s: %s', (origin, expected) => expect(isOurOwnPage(origin, '127.0.0.1:3000')).toBe(expected))
})

describe('format', () => {
  it('shows small costs and free runs', () => {
    expect(['0', '0.015716', '1.2036'].map(formatCost)).toEqual(['free', '$0.0157', '$1.20'])
  })

  it('shows dates in one time zone, for the server and the browser', () => {
    expect(formatDateTime('2026-12-21T20:18:00Z')).toBe('21 Dec 2026, 21:18')
  })

  it('shows durations', () => {
    expect([null, 0.2, 5.25, 70].map(formatSeconds)).toEqual(['still running', 'under 1 s', '5.3 s', '70 s'])
  })

  it('never rounds up to 100%', () => {
    expect(percentage({ passed: 999, total: 1000 })).toBe(99)
    expect(percentage({ passed: 0, total: 0 })).toBe(0)
  })

  it('turns codes into words', () => expect(humanize('needs_human')).toBe('Needs human'))

  it.each([['3', 3], ['0', 1], ['-1', 1], ['1.5', 1], ['x', 1], [undefined, 1]])('reads page %s as %i', (value, page) =>
    expect(pageNumber(value)).toBe(page))
})

describe('errorMessage', () => {
  const failed = (status: number, detail?: unknown) => ({ status, data: { detail } })

  it('says what to do', () => {
    expect(errorMessage(failed(401, 'sign in first'))).toContain('Sign in again')
    expect(errorMessage(failed(401, 'wrong username or password'))).toBe('Wrong username or password.')
    expect(errorMessage(failed(422, [{ type: 'missing' }]))).toBe('Check what you filled in.')
    expect(errorMessage(failed(502))).toContain('cannot be reached')
    expect(errorMessage({ statusCode: 429 })).toContain('Wait a minute')
    expect(errorMessage(new Error('x'))).toContain('cannot be reached')
  })
})
