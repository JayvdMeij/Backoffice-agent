/** Only allows a path on this site, so a link to the login page cannot send someone elsewhere. */
export function safePath(value: unknown): string {
  return typeof value === 'string' && /^\/(?![/\\])/.test(value) ? value : '/'
}
