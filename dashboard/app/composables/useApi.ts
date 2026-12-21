/** Reads from the backend. When the session has ended, it goes to the login page. */
export function useApi<T>(path: MaybeRefOrGetter<string>, query?: MaybeRefOrGetter<Record<string, string | number | undefined>>) {
  const { user } = useSession()
  const route = useRoute()
  return useFetch<T>(() => `/api${toValue(path)}`, {
    query: computed(() => toValue(query)),
    async onResponseError({ response }) {
      if (response.status !== 401) return
      user.value = null
      await navigateTo({ path: '/login', query: { next: route.fullPath } })
    },
  })
}
