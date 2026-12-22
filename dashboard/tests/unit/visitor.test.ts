import { describe, expect, it } from 'vitest'
import { visitorAddress } from '../../server/utils/visitor'

describe('visitorAddress', () => {
  it('uses only the address that the proxy added', () => {
    expect(visitorAddress('1.1.1.1, 203.0.113.9', '10.0.0.1', true)).toBe('203.0.113.9')
  })

  it('ignores the header when there is no proxy', () => {
    expect(visitorAddress('1.1.1.1', '10.0.0.1', false)).toBe('10.0.0.1')
  })

  it('falls back to the connection, and to nothing', () => {
    expect(visitorAddress(undefined, '10.0.0.1', true)).toBe('10.0.0.1')
    expect(visitorAddress(undefined, undefined, true)).toBe('')
  })
})
