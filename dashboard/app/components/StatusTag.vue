<script setup lang="ts">
const { status } = defineProps<{ status: string }>()

const LOOKS: Record<string, { sign: string, tone: string, word: string }> = {
  good: { sign: '✓', tone: 'good', word: 'Fits' },
  bad: { sign: '✕', tone: 'bad', word: 'Does not fit' },
  unsure: { sign: '?', tone: 'unsure', word: 'Unclear' },
  neutral: { sign: '–', tone: 'neutral', word: 'Not stated' },
  approved: { sign: '✓', tone: 'good', word: 'Approved' },
  rejected: { sign: '✕', tone: 'bad', word: 'Rejected' },
  pending: { sign: '…', tone: 'unsure', word: 'Waiting' },
  succeeded: { sign: '✓', tone: 'good', word: 'Succeeded' },
  failed: { sign: '✕', tone: 'bad', word: 'Failed' },
  running: { sign: '…', tone: 'unsure', word: 'Running' },
  started: { sign: '…', tone: 'unsure', word: 'Started' },
}
const look = computed(() => LOOKS[status] ?? { sign: '', tone: 'neutral', word: humanize(status) })
</script>

<template>
  <span
    class="tag"
    :class="look.tone"
  ><span aria-hidden="true">{{ look.sign }}</span> {{ look.word }}</span>
</template>

<style scoped>
.tag {
  font-size: 0.875rem;
  font-weight: 600;
  white-space: nowrap;
}

.good { color: var(--good); }
.bad { color: var(--bad); }
.unsure { color: var(--unsure); }
.neutral { color: var(--ink-2); }
</style>
