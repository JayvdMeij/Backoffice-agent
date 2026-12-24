<script setup lang="ts">
const { onApproval } = defineProps<{ onApproval: string, busy: boolean, problem: string | null, changed: boolean, usable: boolean }>()
const emit = defineEmits<{ approve: [], reject: [reason: string] }>()

const rejecting = ref(false)
const reason = ref('')
const field = useTemplateRef('field')

async function startRejecting() {
  rejecting.value = true
  await nextTick()
  field.value?.focus()
}
</script>

<template>
  <section
    class="panel stack decision"
    aria-label="Your decision"
  >
    <p
      v-if="problem"
      class="problem"
      role="alert"
    >
      {{ problem }}
    </p>
    <form
      v-if="rejecting"
      class="stack"
      @submit.prevent="emit('reject', reason)"
    >
      <div>
        <label for="reason">What is wrong with this draft?</label>
        <textarea
          id="reason"
          ref="field"
          v-model="reason"
          rows="3"
          maxlength="2000"
          required
        />
      </div>
      <div class="row">
        <button
          type="submit"
          class="primary"
          :disabled="busy || !reason.trim()"
        >
          Reject
        </button>
        <button
          type="button"
          :disabled="busy"
          @click="rejecting = false"
        >
          Cancel
        </button>
      </div>
    </form>
    <div
      v-else
      class="choice"
    >
      <div class="row">
        <button
          type="button"
          class="primary"
          :disabled="busy || !usable"
          @click="emit('approve')"
        >
          {{ changed ? 'Approve with changes' : 'Approve' }}
        </button>
        <button
          type="button"
          :disabled="busy"
          @click="startRejecting"
        >
          Reject
        </button>
      </div>
      <p class="muted">
        Approving takes effect right away. {{ onApproval }}
      </p>
    </div>
  </section>
</template>

<style scoped>
.choice {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem 1.25rem;
}

.choice p {
  flex: 1 1 16rem;
  font-size: 0.875rem;
}

.decision {
  position: sticky;
  bottom: 0.75rem;
  box-shadow: 0 2px 12px rgb(0 0 0 / 0.14);
}
</style>
