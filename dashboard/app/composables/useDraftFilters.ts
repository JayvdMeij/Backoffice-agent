import type { DraftStatus } from '#shared/types/api'

const STATUSES: DraftStatus[] = ['pending', 'approved', 'rejected']
const PAGE_SIZE = 25

/** Keeps the filters in the address, so a filtered list can be shared and the back button works. */
export function useDraftFilters() {
  const route = useRoute()

  const status = computed(() => STATUSES.find(known => known === route.query.status) ?? 'pending')
  const workflow = computed(() => (typeof route.query.workflow === 'string' ? route.query.workflow : ''))
  const page = computed(() => pageNumber(route.query.page))
  const query = computed(() => ({
    status: status.value,
    workflow: workflow.value || undefined,
    limit: PAGE_SIZE,
    offset: (page.value - 1) * PAGE_SIZE,
  }))

  /** Changing a filter goes back to the first page. */
  function link(changes: { status?: DraftStatus, workflow?: string }) {
    const next = { status: status.value, workflow: workflow.value, ...changes }
    return { path: '/', query: { status: next.status, workflow: next.workflow || undefined } }
  }

  return { statuses: STATUSES, status, workflow, page, pageSize: PAGE_SIZE, query, link }
}
