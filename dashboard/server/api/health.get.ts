import type { BackendHealth } from '#shared/types/health'

/**
 * Proxies the backend health check, so the browser never needs the backend URL.
 * A backend that is down is a normal answer here, not a dashboard error.
 */
export default defineEventHandler(async (event): Promise<BackendHealth> => {
  const { backendUrl, demo } = useRuntimeConfig(event)
  try {
    const health = await $fetch<{ status: string, version: string }>('/health', {
      baseURL: backendUrl,
      timeout: 3000,
      retry: 0,
    })
    return health.status === 'ok'
      ? { status: 'ok', version: health.version, demo }
      : { status: 'unreachable', version: null, demo }
  }
  catch {
    return { status: 'unreachable', version: null, demo }
  }
})
