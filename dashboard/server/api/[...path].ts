/**
 * Passes requests on to the backend, which checks the session and the role.
 * A change must come from our own pages. The cookie is SameSite=Strict too; this is a second lock.
 */
export default defineEventHandler((event) => {
  if (event.method !== 'GET' && !isOurOwnPage(getHeader(event, 'origin'), getRequestHost(event))) {
    throw createError({ statusCode: 403, statusMessage: 'Request from another site' })
  }
  const { backendUrl, behindProxy } = useRuntimeConfig(event)
  // Added to the backend address as text. Resolving it as a URL would let "//host" pick another host.
  return proxyRequest(event, `${backendUrl}${event.path.slice('/api'.length)}`, {
    // Always set, so a visitor cannot choose it.
    headers: {
      'x-draftline-visitor': visitorAddress(
        getHeader(event, 'x-forwarded-for'), event.node.req.socket?.remoteAddress, behindProxy,
      ),
    },
  })
})
