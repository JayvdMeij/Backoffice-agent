import type { Rate } from '#shared/types/api'

// A fixed time zone: the server and the browser must show the same text.
const DATE_TIME = new Intl.DateTimeFormat('en-GB', {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  timeZone: 'Europe/Amsterdam',
})

export function formatDateTime(value: string): string {
  return DATE_TIME.format(new Date(value))
}

/** Shows small amounts too: a run often costs less than a cent. */
export function formatCost(value: string): string {
  const amount = Number(value)
  return amount === 0 ? 'free' : `$${amount.toFixed(amount < 0.1 ? 4 : 2)}`
}

export function formatSeconds(seconds: number | null): string {
  if (seconds === null) return 'still running'
  return seconds < 1 ? 'under 1 s' : `${seconds.toFixed(seconds < 10 ? 1 : 0)} s`
}

/** Turns a code such as `needs_human` into words. */
export function humanize(code: string): string {
  const words = code.replaceAll('_', ' ')
  return words.charAt(0).toUpperCase() + words.slice(1)
}

export function percentage({ passed, total }: Rate): number {
  return total ? Math.floor((passed / total) * 100) : 0
}
