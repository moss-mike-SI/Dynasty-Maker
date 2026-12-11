/** Display helpers only. They format numbers from the API; they never compute new ones. */
export const pct = (x: number | null | undefined): string =>
  x === null || x === undefined ? '—' : `${(x * 100).toFixed(0)}%`

export const signed = (x: number): string => `${x > 0 ? '+' : ''}${x.toFixed(1)}`
