/** Tells whether the Origin header of a request belongs to the host it was sent to. */
export function isOurOwnPage(origin: string | undefined, host: string): boolean {
  if (!origin || !URL.canParse(origin)) return false
  return new URL(origin).host === host
}
