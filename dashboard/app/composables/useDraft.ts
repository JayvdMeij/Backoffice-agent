import type { Correction, DraftDetail } from '#shared/types/api'

/** One draft and everything a reviewer can do with it. */
export async function useDraft(id: string) {
  const busy = ref(false)
  const problem = ref<string | null>(null)
  const { data: draft, error, refresh } = await useApi<DraftDetail>(`/drafts/${id}`)

  async function send(action: string, body?: object): Promise<boolean> {
    busy.value = true
    problem.value = null
    try {
      draft.value = await $fetch<DraftDetail>(`/api/drafts/${id}/${action}`, { method: 'POST', body })
      return true
    }
    catch (failure) {
      problem.value = errorMessage(failure)
      // Someone else may have decided in the meantime.
      await refresh()
      return false
    }
    finally {
      busy.value = false
    }
  }

  return {
    draft,
    error,
    busy,
    problem,
    approve: (editedText?: string) => send('approve', { edited_text: editedText ?? null }),
    reject: (reason: string) => send('reject', { reason }),
    makeEvalCase: (correction: Correction) => send('eval-case', { correction }),
  }
}
