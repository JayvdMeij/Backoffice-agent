<script setup lang="ts">
import type { RunDetail } from '#shared/types/api'

useHead({ title: 'Run' })

const route = useRoute()
const { data, error } = await useApi<RunDetail>(`/runs/${route.params.id}`)
</script>

<template>
  <div class="page">
    <p
      v-if="error"
      class="problem"
      role="alert"
    >
      {{ error.statusCode === 404 ? 'This run does not exist.' : errorMessage(error) }}
    </p>
    <template v-else-if="data">
      <header class="stack">
        <h1>{{ humanize(data.run.workflow) }}, {{ formatDateTime(data.run.started_at) }}</h1>
        <div class="row">
          <StatusTag :status="data.run.status" />
          <span>{{ data.run.mode }} mode</span>
          <span>version {{ data.run.workflow_version }}</span>
          <span>{{ formatCost(data.run.cost_usd) }}</span>
          <span>{{ formatSeconds(data.run.seconds) }}</span>
          <span>as of {{ data.run.as_of }}</span>
          <NuxtLink
            v-if="data.draft_id"
            :to="`/drafts/${data.draft_id}`"
          >
            Draft
          </NuxtLink>
        </div>
      </header>
      <p
        v-if="data.run.error"
        class="problem"
      >
        {{ data.run.error }}
      </p>
      <p
        v-if="!data.steps.length"
        class="panel"
      >
        This run has no answer from a model.
      </p>
      <section
        v-for="(step, index) in data.steps"
        :key="index"
        class="panel stack"
      >
        <div class="row">
          <h2>{{ index + 1 }}. {{ humanize(step.name) }}</h2>
          <StatusTag :status="step.status" />
        </div>
        <dl class="facts">
          <div>
            <dt>Model</dt>
            <dd>{{ step.model }}</dd>
          </div>
          <div>
            <dt>Prompt</dt>
            <dd>{{ step.prompt }} <code>{{ step.prompt_hash }}</code></dd>
          </div>
          <div>
            <dt>Tokens in and out</dt>
            <dd>{{ step.input_tokens.toLocaleString('en-GB') }} and {{ step.output_tokens.toLocaleString('en-GB') }}</dd>
          </div>
          <div>
            <dt>Cost</dt>
            <dd>{{ formatCost(step.cost_usd) }}</dd>
          </div>
          <div>
            <dt>Duration</dt>
            <dd>{{ formatSeconds(step.duration_ms / 1000) }}</dd>
          </div>
        </dl>
        <p
          v-if="step.error"
          class="problem"
        >
          {{ step.error }}
        </p>
        <p class="refs">
          <span class="muted">Read:</span> {{ step.input_refs.join(', ') }}
        </p>
        <details v-if="step.output !== null">
          <summary>Answer of the model, without contact details</summary>
          <pre tabindex="0">{{ JSON.stringify(step.output, null, 2) }}</pre>
        </details>
      </section>
    </template>
  </div>
</template>

<style scoped>
.facts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(11rem, 1fr));
  gap: 0.75rem;
}

.refs {
  overflow-wrap: anywhere;
}

dt {
  color: var(--ink-2);
  font-size: 0.875rem;
}
</style>
