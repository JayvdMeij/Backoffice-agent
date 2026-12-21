/** Reads a page number from the address. Anything strange means the first page. */
export function pageNumber(value: unknown): number {
  const page = Number(value)
  return Number.isInteger(page) && page > 0 && page < 10_000 ? page : 1
}
