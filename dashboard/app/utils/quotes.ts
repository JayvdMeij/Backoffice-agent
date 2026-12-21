import type { SourceRef, SourceText } from '#shared/types/api'

export interface TextPart {
  text: string
  marked: boolean
}

type Range = [start: number, end: number]

/** Finds a quote in a text. Line breaks and repeated spaces do not matter, like in the backend. */
export function findQuote(text: string, quote: string): Range | null {
  const words = quote.trim().split(/\s+/).filter(Boolean)
  if (!words.length) return null
  const pattern = words.map(word => word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('\\s+')
  const match = new RegExp(pattern).exec(text)
  return match ? [match.index, match.index + match[0].length] : null
}

/** Cuts a text into parts, so quotes can be marked without ever building HTML. */
export function markQuotes(text: string, quotes: string[]): TextPart[] {
  const ranges = quotes
    .map(quote => findQuote(text, quote))
    .filter(range => range !== null)
    .sort((a, b) => a[0] - b[0])
  const parts: TextPart[] = []
  let position = 0
  for (const [start, end] of ranges) {
    if (end <= position) continue
    const from = Math.max(start, position)
    if (from > position) parts.push({ text: text.slice(position, from), marked: false })
    parts.push({ text: text.slice(from, end), marked: true })
    position = end
  }
  if (position < text.length) parts.push({ text: text.slice(position), marked: false })
  return parts
}

/** Tells whether the source really contains the quote. */
export function isFound(ref: SourceRef, sources: SourceText[]): boolean {
  const source = sources.find(({ id }) => id === ref.segment_id)
  return source !== undefined && findQuote(source.text, ref.quote) !== null
}
