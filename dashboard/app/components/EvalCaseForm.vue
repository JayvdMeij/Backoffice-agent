<script setup lang="ts">
import type { Correction, CorrectionField } from '#shared/types/api'

const { fields } = defineProps<{ fields: CorrectionField[], busy: boolean, problem: string | null }>()
const emit = defineEmits<{ make: [correction: Correction] }>()

const { chosen, complete, choose } = useCorrection(() => fields)
</script>

<template>
  <form
    class="panel stack"
    @submit.prevent="emit('make', chosen)"
  >
    <h2>Make an eval case of this rejection</h2>
    <p>What should the draft have said? From then on, every eval checks this case.</p>
    <p
      v-if="problem"
      class="problem"
      role="alert"
    >
      {{ problem }}
    </p>
    <fieldset
      v-for="field in fields"
      :key="field.name"
    >
      <legend>{{ field.label }}</legend>
      <label
        v-for="(label, option) in field.options"
        :key="option"
        class="option"
      >
        <input
          :type="field.multiple ? 'checkbox' : 'radio'"
          :name="field.name"
          :value="option"
          :checked="chosen[field.name]?.includes(option)"
          @change="choose(field, option)"
        >
        {{ label }}
      </label>
    </fieldset>
    <div>
      <button
        type="submit"
        class="primary"
        :disabled="busy || !complete"
      >
        Make eval case
      </button>
    </div>
  </form>
</template>

<style scoped>
fieldset {
  border: 0;
}

legend {
  padding: 0;
  font-weight: 600;
}

.option {
  display: inline-flex;
  align-items: center;
  gap: 0.375rem;
  margin-right: 1.25rem;
  font-weight: 400;
}
</style>
