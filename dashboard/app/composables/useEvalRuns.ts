import type { EvalRun } from '#shared/types/api'

/** The measurements of one workflow. Starts with the workflow that has the most runs. */
export function useEvalRuns(all: MaybeRefOrGetter<EvalRun[] | undefined>) {
  const route = useRoute()
  const runs = computed(() => toValue(all) ?? [])
  const workflows = computed(() => {
    const counts = new Map<string, number>()
    for (const { workflow } of runs.value) counts.set(workflow, (counts.get(workflow) ?? 0) + 1)
    return [...counts].sort((a, b) => b[1] - a[1]).map(([name]) => name)
  })
  const workflow = computed(() => workflows.value.find(name => name === route.query.workflow) ?? workflows.value[0])
  const shown = computed(() => runs.value.filter(run => run.workflow === workflow.value))
  const categories = computed(() => [...new Set(shown.value.flatMap(run => Object.keys(run.categories)))].sort())
  const trend = computed(() => trendRuns(shown.value))
  return { workflows, workflow, shown, categories, trend }
}
