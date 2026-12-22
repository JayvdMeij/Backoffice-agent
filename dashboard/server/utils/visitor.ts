/**
 * The address of the visitor, for the limit on requests. A visitor can send an
 * `X-Forwarded-For` header too. The proxy adds the real address at the end, so only that counts.
 */
export function visitorAddress(
  forwardedFor: string | undefined, connection: string | undefined, behindProxy: boolean,
): string {
  const added = behindProxy ? forwardedFor?.split(',').at(-1)?.trim() : undefined
  return added || connection || ''
}
