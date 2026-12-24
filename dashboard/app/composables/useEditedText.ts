/** The text of a draft while a reviewer changes it. Only a real change is sent. */
export function useEditedText(original: string | undefined) {
  const text = ref(original ?? '')
  const changed = computed(() => original !== undefined && text.value.trim() !== original.trim())
  const usable = computed(() => original === undefined || text.value.trim() !== '')

  return {
    text,
    changed,
    usable,
    toSend: computed(() => changed.value ? text.value : undefined),
    reset: () => { text.value = original ?? '' },
  }
}
