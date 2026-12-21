import type { EvalRun } from '#shared/types/api'

/**
 * Picks the runs that say something about progress, oldest first.
 *
 * Trials on a few cases are left out. A run counts when it has at least as many cases as every
 * run before it, and at least half of the cases of the largest run.
 */
export function trendRuns(runs: EvalRun[]): EvalRun[] {
  const largest = Math.max(0, ...runs.map(run => run.cases.total))
  let most = largest / 2
  return runs
    .toSorted((a, b) => a.created_at.localeCompare(b.created_at))
    .filter((run) => {
      if (run.cases.total < most) return false
      most = run.cases.total
      return true
    })
}
