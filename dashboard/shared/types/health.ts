export interface BackendHealth {
  status: 'ok' | 'unreachable'
  version: string | null
}
