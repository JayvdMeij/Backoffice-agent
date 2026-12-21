import type { Correction, CorrectionField } from '#shared/types/api'

/** The answers on the form that a workflow asks for. */
export function useCorrection(fields: MaybeRefOrGetter<CorrectionField[]>) {
  const chosen = ref<Correction>(Object.fromEntries(toValue(fields).map(({ name }) => [name, []])))
  const complete = computed(() => toValue(fields).every(field => field.multiple || chosen.value[field.name]?.length === 1))

  function choose({ name, multiple }: CorrectionField, option: string) {
    const current = chosen.value[name] ?? []
    if (!multiple) chosen.value[name] = [option]
    else if (current.includes(option)) chosen.value[name] = current.filter(other => other !== option)
    else chosen.value[name] = [...current, option]
  }

  return { chosen, complete, choose }
}
