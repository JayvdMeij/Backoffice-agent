import type { Me } from '#shared/types/api'

/** The signed-in user. The backend checks every request; this only decides what to show. */
export function useSession() {
  const user = useState<Me | null>('user', () => null)
  const isReviewer = computed(() => user.value?.role === 'reviewer')
  const request = useRequestFetch()

  async function load() {
    user.value = await request<Me>('/api/me').catch(() => null)
  }

  /** Returns a message when it did not work, like `viewDemo`. */
  function signIn(username: string, password: string) {
    return start('/api/login', { username, password })
  }

  /** Only works in the public demo. */
  function viewDemo() {
    return start('/api/demo-login')
  }

  async function start(path: string, body?: Record<string, string>): Promise<string | null> {
    try {
      user.value = await $fetch<Me>(path, { method: 'POST', body })
      return null
    }
    catch (error) {
      return errorMessage(error)
    }
  }

  async function signOut() {
    await $fetch('/api/logout', { method: 'POST' }).catch(() => null)
    user.value = null
    clearNuxtData()
    await navigateTo('/login')
  }

  return { user, isReviewer, load, signIn, viewDemo, signOut }
}
