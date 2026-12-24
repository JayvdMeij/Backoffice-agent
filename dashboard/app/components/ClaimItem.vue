<script setup lang="ts">
import type { Claim, SourceText } from '#shared/types/api'

const { claim, sources } = defineProps<{ claim: Claim, sources: SourceText[], selected: boolean, showStatus?: boolean }>()
const emit = defineEmits<{ select: [] }>()

const found = computed(() => claim.sources.filter(ref => isFound(ref, sources)))
const invented = computed(() => claim.sources.length - found.value.length)
</script>

<template>
  <li
    class="claim"
    :class="{ selected }"
  >
    <div class="row head">
      <strong>{{ humanize(claim.label) }}</strong>
      <StatusTag
        v-if="showStatus"
        :status="claim.status"
      />
    </div>
    <p>{{ claim.text }}</p>
    <button
      v-if="found.length"
      type="button"
      class="quiet show"
      :aria-pressed="selected"
      @click="emit('select')"
    >
      Show in the source
    </button>
    <p
      v-if="invented && sources.length"
      class="invented"
    >
      {{ invented === 1 ? 'A quote was' : `${invented} quotes were` }} not found in the source
    </p>
  </li>
</template>

<style scoped>
.claim {
  padding: 0.625rem 0.75rem;
  border-left: 3px solid transparent;
  list-style: none;
}

.claim + .claim {
  border-top: 1px solid var(--line);
}

.claim p {
  white-space: pre-line;
}

.selected {
  border-left-color: var(--accent);
  background: var(--accent-soft);
}

.head {
  justify-content: space-between;
}

.show {
  margin-left: -0.5rem;
  padding-block: 0.125rem;
}

.invented {
  color: var(--bad);
  font-size: 0.875rem;
  font-weight: 600;
}
</style>
