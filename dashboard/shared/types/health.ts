export interface BackendHealth {
  status: 'ok' | 'unreachable'
  version: string | null
  /** The public demo, where anyone can look around. */
  demo: boolean
}
