/** Sends everyone who is not signed in to the login page. The backend guards the data itself. */
export default defineNuxtRouteMiddleware(async (to) => {
  const { user, load } = useSession()
  if (import.meta.server && !user.value && useRequestHeaders(['cookie']).cookie?.includes('draftline_session=')) {
    await load()
  }
  if (to.path === '/login') return user.value ? navigateTo('/') : undefined
  if (!user.value) return navigateTo({ path: '/login', query: { next: to.fullPath } })
})
