<script setup lang="ts">
import type { NewCase } from '#shared/types/api'

const { made, workflow } = defineProps<{ made: NewCase, workflow: string }>()

const MESSAGES = {
  fails: 'It fails with the answer you rejected, as it should. It passes once the mistake is fixed.',
  passes: 'It already passes, so it does not catch this mistake. The rejection may be about something the case does not check.',
  needs_live_run: 'There is no saved answer for it. Run it live once before you commit it, or the checks on GitHub will fail:',
  not_saved: 'This server cannot write to the repository. Save the text below yourself.',
}
const command = computed(() => `uv run --env-file ../.env draftline eval ${workflow} --case ${made.case_id} --mode live --record --budget-usd 0.20`)
</script>

<template>
  <section
    class="panel stack"
    aria-label="Eval case"
  >
    <h2>Eval case {{ made.case_id }}</h2>
    <p role="status">
      {{ MESSAGES[made.outcome] }}
    </p>
    <pre
      v-if="made.outcome === 'needs_live_run'"
      tabindex="0"
    >{{ command }}</pre>
    <p v-if="made.failed_checks.length && made.outcome === 'fails'">
      Failed checks: <code>{{ made.failed_checks.join(', ') }}</code>
    </p>
    <p v-if="made.split === 'holdout'">
      This input was already used to test for progress (holdout), so the new case joins that group. Do not use it to improve prompts.
    </p>
    <template v-if="made.files.length">
      <p>Read these files for names and other personal data, and then commit them:</p>
      <ul>
        <li
          v-for="file in made.files"
          :key="file"
        >
          <code>{{ file }}</code>
        </li>
      </ul>
    </template>
    <template v-if="made.possible_names.length">
      <p>These parts may contain a name:</p>
      <ul>
        <li
          v-for="text in made.possible_names"
          :key="text"
        >
          {{ text }}
        </li>
      </ul>
    </template>
    <details :open="made.outcome === 'not_saved'">
      <summary>Show the case</summary>
      <pre tabindex="0">{{ made.yaml }}</pre>
    </details>
  </section>
</template>

<style scoped>
ul {
  padding-left: 1.25rem;
  overflow-wrap: anywhere;
}
</style>
