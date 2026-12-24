<script setup lang="ts">
const { label, original, edited, editable } = defineProps<{ label: string, original: string, edited: string | null, editable: boolean, changed: boolean }>()
const text = defineModel<string>({ required: true })
const emit = defineEmits<{ reset: [] }>()

// Until the page works, typing would be lost.
const ready = ref(false)
onMounted(() => {
  ready.value = true
})
</script>

<template>
  <section
    class="panel stack"
    :aria-label="label"
  >
    <template v-if="editable">
      <label for="edited-text">{{ label }}</label>
      <textarea
        id="edited-text"
        v-model="text"
        rows="14"
        maxlength="20000"
        :disabled="!ready"
      />
      <div
        v-if="changed"
        class="row"
      >
        <p class="muted">
          You changed this text. Your changes are not checked against the sources.
        </p>
        <button
          type="button"
          class="quiet"
          @click="emit('reset')"
        >
          Undo changes
        </button>
      </div>
    </template>
    <template v-else>
      <h2>{{ label }}</h2>
      <p class="written">
        {{ edited ?? original }}
      </p>
      <template v-if="edited">
        <p class="muted">
          The reviewer changed this text. It was not checked against the sources.
        </p>
        <details>
          <summary>What Draftline proposed</summary>
          <p class="written">
            {{ original }}
          </p>
        </details>
      </template>
    </template>
  </section>
</template>

<style scoped>
.written {
  white-space: pre-line;
}
</style>
