<script setup lang="ts">
import type { SourceRef, SourceText } from '#shared/types/api'

const { sources, highlighted } = defineProps<{ sources: SourceText[], highlighted: SourceRef[] }>()
const emit = defineEmits<{ back: [] }>()

const panel = useTemplateRef('panel')
const segments = computed(() => sources.map(({ id, text }) => ({
  id,
  parts: markQuotes(text, highlighted.filter(ref => ref.segment_id === id).map(ref => ref.quote)),
})))

/** Brings the first quote into view, and moves the keyboard there too. */
async function showFirst() {
  await nextTick()
  const mark = panel.value?.querySelector('mark')
  mark?.focus({ preventScroll: true })
  mark?.scrollIntoView({ block: 'center' })
}

defineExpose({ showFirst })
</script>

<template>
  <section
    ref="panel"
    class="panel sources"
    aria-label="Source text"
  >
    <div class="row top">
      <h2>Source</h2>
      <button
        v-if="highlighted.length"
        type="button"
        class="quiet"
        @click="emit('back')"
      >
        Back to the claim
      </button>
    </div>
    <p
      v-if="!sources.length"
      class="muted"
    >
      The source text of this draft was not saved.
    </p>
    <section
      v-for="segment in segments"
      :key="segment.id"
      class="segment"
    >
      <h3>{{ segment.id }}</h3>
      <!-- eslint-disable-next-line -- on one line, because the text keeps line breaks and ours would show -->
      <p class="source"><template v-for="(part, index) in segment.parts" :key="index"><mark v-if="part.marked" tabindex="-1">{{ part.text }}</mark><template v-else>{{ part.text }}</template></template></p>
    </section>
  </section>
</template>

<style scoped>
.sources {
  padding-top: 0;
}

.top {
  position: sticky;
  top: 0;
  justify-content: space-between;
  min-height: 3rem;
  margin-inline: -1.125rem;
  padding: 0.375rem 1.125rem;
  border-bottom: 1px solid var(--line);
  background: var(--panel);
}

.segment {
  padding-top: 0.875rem;
}

h3 {
  color: var(--ink-2);
  font: 0.8125rem/1.4 var(--mono);
}
</style>
