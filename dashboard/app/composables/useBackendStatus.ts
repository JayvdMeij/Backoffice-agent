import type { BackendHealth } from '#shared/types/health'

/** Loads the backend status and turns it into a label for the page. */
export function useBackendStatus() {
  const { data } = useFetch<BackendHealth>('/api/health', { key: 'backend-status' })

  const label = computed(() => `backend: ${data.value?.status ?? 'unreachable'}`)
  const version = computed(() => data.value?.version ?? null)

  const isDemo = computed(() => data.value?.demo ?? false)

  return { label, version, isDemo }
}
