import { mockNuxtImport, registerEndpoint } from '@nuxt/test-utils/runtime'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { CorrectionField, EvalRun } from '#shared/types/api'

const { route, navigateTo } = vi.hoisted(() => ({
  route: { path: '/', fullPath: '/', query: {} as Record<string, string> },
  navigateTo: vi.fn(),
}))
mockNuxtImport('useRoute', () => () => route)
mockNuxtImport('navigateTo', () => navigateTo)

beforeEach(() => {
  route.query = {}
  navigateTo.mockClear()
})

describe('useDraftFilters', () => {
  it('starts with drafts that wait', () => {
    const { status, query } = useDraftFilters()

    expect(status.value).toBe('pending')
    expect(query.value).toEqual({ status: 'pending', workflow: undefined, limit: 25, offset: 0 })
  })

  it('reads the address, and ignores a status that does not exist', () => {
    route.query = { status: 'rejected', workflow: 'tenders', page: '3' }
    expect(useDraftFilters().query.value).toMatchObject({ status: 'rejected', workflow: 'tenders', offset: 50 })

    route.query = { status: 'nonsense' }
    expect(useDraftFilters().status.value).toBe('pending')
  })

  it('goes back to the first page when a filter changes', () => {
    route.query = { status: 'rejected', workflow: 'tenders', page: '3' }

    expect(useDraftFilters().link({ workflow: '' }).query).toEqual({ status: 'rejected', workflow: undefined })
  })
})

describe('useCorrection', () => {
  const one: CorrectionField = { name: 'decision', label: 'Decision', options: { go: 'Go', no_go: 'No go' }, multiple: false }
  const many: CorrectionField = { name: 'criteria', label: 'Criteria', options: { a: 'A', b: 'B' }, multiple: true }

  it('is complete once every single choice is made', () => {
    const { chosen, complete, choose } = useCorrection([one, many])
    expect(complete.value).toBe(false)

    choose(one, 'go')
    choose(one, 'no_go')
    choose(many, 'a')
    choose(many, 'b')
    choose(many, 'a')

    expect(complete.value).toBe(true)
    expect(chosen.value).toEqual({ decision: ['no_go'], criteria: ['b'] })
  })
})

describe('useEditedText', () => {
  it('sends only a real change', () => {
    const { text, changed, toSend, reset } = useEditedText('Hello')
    text.value = 'Hello \n'
    expect(changed.value).toBe(false)
    expect(toSend.value).toBeUndefined()

    text.value = 'Hi'
    expect(toSend.value).toBe('Hi')

    reset()
    expect(text.value).toBe('Hello')
  })

  it('refuses an empty text, but not a draft without one', () => {
    const { text, usable } = useEditedText('Hello')
    text.value = ' '

    expect(usable.value).toBe(false)
    expect(useEditedText(undefined)).toMatchObject({ usable: { value: true }, changed: { value: false } })
  })
})

describe('useEvalRuns', () => {
  const run = (workflow: string, category: string) => ({
    workflow,
    created_at: '2026-12-21T10:00:00Z',
    cases: { passed: 1, total: 1 },
    categories: { [category]: { passed: 1, total: 1 } },
  }) as unknown as EvalRun

  it('starts with the workflow that has the most runs', () => {
    const all = [run('example', 'a'), run('tenders', 'c'), run('tenders', 'b')]
    const { workflow, workflows, shown, categories } = useEvalRuns(all)

    expect([workflow.value, workflows.value]).toEqual(['tenders', ['tenders', 'example']])
    expect([shown.value.length, categories.value]).toEqual([2, ['b', 'c']])
  })

  it('has nothing to show without runs', () => {
    expect(useEvalRuns(undefined).workflow.value).toBeUndefined()
  })
})

describe('useSession', () => {
  it('signs in and knows the role', async () => {
    registerEndpoint('/api/login', { method: 'POST', handler: () => ({ username: 'rita', role: 'reviewer' }) })
    const { user, isReviewer, signIn } = useSession()

    expect(await signIn('rita', 'secret')).toBeNull()
    expect([user.value?.username, isReviewer.value]).toEqual(['rita', true])
  })

  it('explains a wrong password', async () => {
    registerEndpoint('/api/login', {
      method: 'POST',
      handler: () => { throw Object.assign(new Error('no'), { statusCode: 401 }) },
    })
    const { user, signIn } = useSession()
    user.value = null

    expect(await signIn('rita', 'wrong')).toBeTruthy()
    expect(user.value).toBeNull()
  })

  it('starts the demo without a password', async () => {
    registerEndpoint('/api/demo-login', { method: 'POST', handler: () => ({ username: 'demo', role: 'viewer' }) })
    const { user, isReviewer, viewDemo } = useSession()

    expect(await viewDemo()).toBeNull()
    expect([user.value?.username, isReviewer.value]).toEqual(['demo', false])
  })

  it('goes to the login page after signing out', async () => {
    registerEndpoint('/api/logout', { method: 'POST', handler: () => null })
    const { user, signOut } = useSession()
    user.value = { username: 'rita', role: 'reviewer' }

    await signOut()

    expect(user.value).toBeNull()
    expect(navigateTo).toHaveBeenCalledWith('/login')
  })
})
