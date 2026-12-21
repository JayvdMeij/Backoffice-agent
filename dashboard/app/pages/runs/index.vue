<script setup lang="ts">
import type { RunList } from '#shared/types/api'

useHead({ title: 'Runs' })

const PAGE_SIZE = 25
const route = useRoute()
const page = computed(() => pageNumber(route.query.page))
const { data, error } = await useApi<RunList>('/runs', () => ({ limit: PAGE_SIZE, offset: (page.value - 1) * PAGE_SIZE }))
</script>

<template>
  <div class="page">
    <h1>Runs</h1>
    <p
      v-if="error"
      class="problem"
      role="alert"
    >
      {{ errorMessage(error) }}
    </p>
    <p
      v-else-if="!data?.runs.length"
      class="panel"
    >
      There are no runs yet. Start one with <code>draftline run</code>.
    </p>
    <template v-else>
      <div class="panel scroll">
        <table>
          <thead>
            <tr>
              <th scope="col">
                Started
              </th>
              <th scope="col">
                Workflow
              </th>
              <th scope="col">
                Status
              </th>
              <th scope="col">
                Mode
              </th>
              <th
                scope="col"
                class="number"
              >
                Model calls
              </th>
              <th
                scope="col"
                class="number"
              >
                Cost
              </th>
              <th
                scope="col"
                class="number"
              >
                Duration
              </th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="run in data.runs"
              :key="run.id"
            >
              <td class="when">
                <NuxtLink :to="`/runs/${run.id}`">
                  {{ formatDateTime(run.started_at) }}
                </NuxtLink>
              </td>
              <td>{{ humanize(run.workflow) }}</td>
              <td>
                <StatusTag :status="run.status" />
              </td>
              <td>{{ run.mode }}</td>
              <td class="number">
                {{ run.steps }}
              </td>
              <td class="number">
                {{ formatCost(run.cost_usd) }}
              </td>
              <td class="number">
                {{ formatSeconds(run.seconds) }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <PageLinks
        :page
        :total="data.total"
        :page-size="PAGE_SIZE"
      />
    </template>
  </div>
</template>
