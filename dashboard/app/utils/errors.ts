interface Failure {
  status?: number
  statusCode?: number
  data?: { detail?: unknown }
}

/** Explains a failed request in one sentence. */
export function errorMessage(error: unknown): string {
  const { status, statusCode, data } = (error ?? {}) as Failure
  const code = status ?? statusCode
  const detail = data?.detail
  if (code === 401 && detail === 'sign in first') return 'Your session has ended. Sign in again.'
  if (typeof detail === 'string') return `${detail.charAt(0).toUpperCase()}${detail.slice(1)}.`
  if (code === 422) return 'Check what you filled in.'
  if (code === 429) return 'Too many requests. Wait a minute and try again.'
  return 'The backend cannot be reached. Try again in a moment.'
}
