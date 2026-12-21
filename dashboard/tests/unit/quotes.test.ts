import { describe, expect, it } from 'vitest'
import { findQuote, isFound, markQuotes } from '~/utils/quotes'

const marked = (text: string, quotes: string[]) =>
  markQuotes(text, quotes).map(part => (part.marked ? `[${part.text}]` : part.text)).join('')

describe('marking quotes', () => {
  it('marks a quote and keeps all other text', () => {
    expect(marked('We need two pumps soon.', ['two pumps'])).toBe('We need [two pumps] soon.')
  })

  it('does not care about line breaks and repeated spaces', () => {
    expect(marked('We need two\n   pumps.', ['need two pumps'])).toBe('We [need two\n   pumps].')
  })

  it('reads special characters literally', () => {
    expect(marked('Value (max.) is 1.200', ['(max.)', '1.200'])).toBe('Value [(max.)] is [1.200]')
    expect(findQuote('Value 1x200', '1.200')).toBeNull()
  })

  it('joins quotes that overlap', () => {
    expect(marked('one two three four', ['two three', 'three four', 'two'])).toBe('one [two three][ four]')
  })

  it('never turns text into HTML', () => {
    expect(markQuotes('<img src=x>', ['img'])).toEqual([
      { text: '<', marked: false },
      { text: 'img', marked: true },
      { text: ' src=x>', marked: false },
    ])
  })

  it('finds nothing for an empty or invented quote', () => {
    expect(findQuote('text', '  ')).toBeNull()
    const sources = [{ id: 'a', text: 'two pumps' }]
    expect(isFound({ segment_id: 'a', quote: 'two pumps' }, sources)).toBe(true)
    expect(isFound({ segment_id: 'a', quote: 'three pumps' }, sources)).toBe(false)
    expect(isFound({ segment_id: 'b', quote: 'two pumps' }, sources)).toBe(false)
  })
})
