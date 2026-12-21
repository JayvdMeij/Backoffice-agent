<script setup lang="ts">
import type { EvalRun } from '#shared/types/api'

useHead({ title: 'Evals' })

const { data, error } = await useApi<EvalRun[]>('/evals')
const { workflows, workflow, shown, categories, trend } = useEvalRuns(data)
const choose = (event: Event) => navigateTo({ query: { workflow: (event.target as HTMLSelectElement).value } })
</script>

<template>
  <div class="page">
    <div class="row">
      <h1>Evals</h1>
      <div
        v-if="workflows.length > 1"
        class="row filter"
      >
        <label for="workflow">Workflow</label>
        <select
          id="workflow"
          :value="workflow"
          @change="choose"
        >
          <option
            v-for="name in workflows"
            :key="name"
            :value="name"
          >
            {{ humanize(name) }}
          </option>
        </select>
      </div>
    </div>
    <p
      v-if="error"
      class="problem"
      role="alert"
    >
      {{ errorMessage(error) }}
    </p>
    <p
      v-else-if="!shown.length"
      class="panel"
    >
      There are no live measurements yet. Make one with <code>draftline eval</code>.
    </p>
    <template v-else>
      <section
        v-if="trend.length > 1"
        class="panel"
        aria-label="Trend"
      >
        <TrendChart :runs="trend" />
      </section>
      <section
        class="panel stack"
        aria-label="Measurements"
      >
        <p class="muted">
          Cases passed, for every live run. Runs on a few cases are trials and are not in the chart.
        </p>
        <div class="scroll">
          <table>
            <thead>
              <tr>
                <th scope="col">
                  Run
                </th>
                <th scope="col">
                  Prompt
                </th>
                <th
                  scope="col"
                  class="number"
                >
                  All cases
                </th>
                <th
                  v-for="category in categories"
                  :key="category"
                  scope="col"
                  class="number"
                >
                  {{ humanize(category) }}
                </th>
                <th
                  scope="col"
                  class="number"
                >
                  Cost
                </th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="run in shown"
                :key="run.name"
              >
                <td class="when">
                  <NuxtLink :to="`/evals/${run.workflow}/${run.name}`">
                    {{ formatDateTime(run.created_at) }}
                  </NuxtLink>
                </td>
                <td>{{ run.prompts.join(', ') || '–' }}</td>
                <td class="number">
                  <strong>{{ run.cases.passed }} of {{ run.cases.total }}</strong>
                </td>
                <td
                  v-for="category in categories"
                  :key="category"
                  class="number"
                >
                  <template v-if="run.categories[category]">
                    {{ run.categories[category].passed }} of {{ run.categories[category].total }}
                  </template>
                  <template v-else>
                    –
                  </template>
                </td>
                <td class="number">
                  {{ formatCost(run.cost_usd) }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>
  </div>
</template>

<style scoped>
.filter {
  margin-left: auto;
}
</style>
