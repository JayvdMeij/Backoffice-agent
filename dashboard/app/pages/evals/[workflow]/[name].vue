<script setup lang="ts">
import type { EvalDetail, Json } from '#shared/types/api'

useHead({ title: 'Eval run' })

const route = useRoute()
const { data, error } = await useApi<EvalDetail>(`/evals/${encodeURIComponent(String(route.params.workflow))}/${encodeURIComponent(String(route.params.name))}`)
const show = (value: Json) => (typeof value === 'string' ? value : JSON.stringify(value))
</script>

<template>
  <div class="page">
    <p
      v-if="error"
      class="problem"
      role="alert"
    >
      {{ error.statusCode === 404 ? 'This eval run does not exist.' : errorMessage(error) }}
    </p>
    <template v-else-if="data">
      <header class="stack">
        <h1>{{ data.run.cases.passed }} of {{ data.run.cases.total }} cases passed</h1>
        <div class="row">
          <span>{{ humanize(data.run.workflow) }}, version {{ data.run.workflow_version }}</span>
          <span>{{ formatDateTime(data.run.created_at) }}</span>
          <span>{{ data.run.model }}</span>
          <span>{{ data.run.prompts.join(', ') }}</span>
          <span>{{ formatCost(data.run.cost_usd) }}</span>
          <code>{{ data.run.commit }}</code>
        </div>
      </header>
      <p
        v-if="!data.failed.length"
        class="panel"
      >
        No case failed.
      </p>
      <section
        v-for="item in data.failed"
        :key="item.id"
        class="panel stack"
      >
        <h2>{{ item.id }}</h2>
        <p class="muted">
          {{ humanize(item.category) }}
        </p>
        <p
          v-if="item.error"
          class="problem"
        >
          {{ item.error }}
        </p>
        <div
          v-else
          class="scroll"
        >
          <table>
            <thead>
              <tr>
                <th scope="col">
                  Check
                </th>
                <th scope="col">
                  Expected
                </th>
                <th scope="col">
                  Got
                </th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="score in item.scores.filter(({ passed }) => !passed)"
                :key="score.check"
              >
                <td>{{ score.check }}</td>
                <td>{{ show(score.expected) }}</td>
                <td>{{ show(score.actual) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>
  </div>
</template>
