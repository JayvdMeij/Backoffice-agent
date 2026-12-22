import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { clearNuxtData } from '#imports'
import { flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'
import LoginPage from '~/pages/login.vue'

describe('useBackendStatus', () => {
  beforeEach(() => clearNuxtData('backend-status'))

  it('shows ok and the version when the backend answers', async () => {
    registerEndpoint('/api/health', () => ({ status: 'ok', version: '1.2.3', demo: false }))

    const page = await mountSuspended(LoginPage)
    await flushPromises()

    expect(page.get('[role="status"]').text()).toBe('backend: ok')
    expect(page.text()).toContain('version 1.2.3')
  })

  it('offers a button instead of a password in the demo', async () => {
    registerEndpoint('/api/health', () => ({ status: 'ok', version: '1.2.3', demo: true }))

    const page = await mountSuspended(LoginPage)
    await flushPromises()

    expect(page.get('button').text()).toBe('View demo')
    expect(page.find('input').exists()).toBe(false)
  })

  it('shows unreachable and no version when the backend is down', async () => {
    registerEndpoint('/api/health', () => ({ status: 'unreachable', version: null, demo: false }))

    const page = await mountSuspended(LoginPage)
    await flushPromises()

    expect(page.get('[role="status"]').text()).toBe('backend: unreachable')
    expect(page.text()).not.toContain('version')
  })
})
