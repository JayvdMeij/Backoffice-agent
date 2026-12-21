<script setup lang="ts">
import type { DraftList } from '#shared/types/api'

useHead({ title: 'Drafts' })

const { statuses, status, workflow, page, pageSize, query, link } = useDraftFilters()
const { data, error } = await useApi<DraftList>('/drafts', query)

const NAMES = { pending: 'Waiting', approved: 'Approved', rejected: 'Rejected' }
const EMPTY = {
  pending: 'Nothing is waiting for you. New drafts appear here after a run.',
  approved: 'No draft has been approved yet.',
  rejected: 'No draft has been rejected yet.',
}
const chooseWorkflow = (event: Event) => navigateTo(link({ workflow: (event.target as HTMLSelectElement).value }))
</script>

<template>
  <div class="page">
    <h1>Drafts</h1>
    <div class="row">
      <nav
        class="row"
        aria-label="Status"
      >
        <NuxtLink
          v-for="known in statuses"
          :key="known"
          class="tab"
          :to="link({ status: known })"
          :aria-current="known === status ? 'page' : undefined"
        >
          {{ NAMES[known] }}
        </NuxtLink>
      </nav>
      <div
        v-if="data && data.workflows.length > 1"
        class="row filter"
      >
        <label for="workflow">Workflow</label>
        <select
          id="workflow"
          :value="workflow"
          @change="chooseWorkflow"
        >
          <option value="">
            All
          </option>
          <option
            v-for="name in data.workflows"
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
      v-else-if="!data?.drafts.length"
      class="panel"
    >
      {{ EMPTY[status] }}
    </p>
    <template v-else>
      <div class="panel scroll flush">
        <table>
          <thead>
            <tr>
              <th scope="col">
                Draft
              </th>
              <th scope="col">
                Proposal
              </th>
              <th scope="col">
                Workflow
              </th>
              <th scope="col">
                Made
              </th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="draft in data.drafts"
              :key="draft.id"
            >
              <td class="title">
                <NuxtLink :to="`/drafts/${draft.id}`">
                  {{ draft.title }}
                </NuxtLink>
                <span
                  v-if="draft.warnings"
                  class="warning"
                >
                  {{ draft.warnings }} {{ draft.warnings === 1 ? 'warning' : 'warnings' }}
                </span>
              </td>
              <td>{{ draft.outcome ? humanize(draft.outcome) : '–' }}</td>
              <td>{{ humanize(draft.workflow) }}</td>
              <td class="when">
                {{ formatDateTime(draft.created_at) }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <PageLinks
        :page
        :total="data.total"
        :page-size
      />
    </template>
  </div>
</template>

<style scoped>
.tab {
  padding: 0.25rem 0;
  border-bottom: 2px solid transparent;
  color: var(--ink-2);
  text-decoration: none;
}

.tab:hover {
  color: var(--ink);
}

.tab[aria-current] {
  border-color: var(--accent);
  color: var(--ink);
  font-weight: 600;
}

.filter {
  margin-left: auto;
}

.flush {
  padding: 0.25rem 0.375rem;
}

.title {
  min-width: 14rem;
}

.warning {
  display: block;
  color: var(--bad);
  font-size: 0.875rem;
  font-weight: 600;
}
</style>
