<script setup lang="ts">
import type { Claim } from '#shared/types/api'

const route = useRoute()
const { isReviewer } = useSession()
const { draft, error, busy, problem, approve, reject, makeEvalCase } = await useDraft(String(route.params.id))
const view = computed(() => draft.value?.view)
const { text, changed, usable, toSend, reset } = useEditedText(view.value?.editable?.text)
useHead({ title: () => view.value?.title ?? 'Draft' })

const selected = shallowRef<Claim | null>(null)
const source = useTemplateRef('source')
let origin: HTMLElement | null = null

async function select(claim: Claim) {
  origin = document.activeElement as HTMLElement | null
  selected.value = claim
  await source.value?.showFirst()
}

function back() {
  selected.value = null
  origin?.focus()
}
</script>

<template>
  <div class="page">
    <p
      v-if="error"
      class="problem"
      role="alert"
    >
      {{ error.statusCode === 404 ? 'This draft does not exist.' : errorMessage(error) }}
    </p>
    <template v-else-if="draft && view">
      <header class="stack">
        <h1>{{ view.title }}</h1>
        <div class="row">
          <strong v-if="view.outcome">Proposal: {{ humanize(view.outcome) }}</strong>
          <StatusTag :status="draft.status" />
          <NuxtLink :to="`/runs/${draft.run_id}`">
            Run
          </NuxtLink>
          <a
            v-if="view.link"
            :href="view.link"
            target="_blank"
            rel="noopener noreferrer"
          >Original</a>
        </div>
      </header>
      <div class="columns">
        <div class="stack">
          <ul
            v-if="view.warnings.length"
            class="panel list warnings"
            aria-label="Warnings"
          >
            <ClaimItem
              v-for="(claim, index) in view.warnings"
              :key="index"
              :claim
              :sources="draft.sources"
              :selected="claim === selected"
              @select="select(claim)"
            />
          </ul>
          <section
            class="panel stack"
            aria-label="Summary"
          >
            <p>{{ view.summary }}</p>
            <dl
              v-if="view.facts.length"
              class="facts"
            >
              <div
                v-for="fact in view.facts"
                :key="fact.label"
              >
                <dt>{{ fact.label }}</dt>
                <dd>{{ fact.value }}</dd>
              </div>
            </dl>
            <p v-if="view.missing.length">
              <strong>Not in the source:</strong> {{ view.missing.map(humanize).join(', ') }}
            </p>
            <p
              v-for="note in view.notes"
              :key="note"
              class="muted"
            >
              {{ note }}
            </p>
          </section>
          <EditableText
            v-if="view.editable"
            v-model="text"
            :label="view.editable.label"
            :original="view.editable.text"
            :edited="draft.edited_text"
            :editable="isReviewer && draft.status === 'pending'"
            :changed
            @reset="reset"
          />
          <section
            v-for="group in view.groups"
            :key="group.title"
            class="panel group"
          >
            <h2>{{ group.title }}</h2>
            <ul class="list">
              <ClaimItem
                v-for="(claim, index) in group.claims"
                :key="index"
                :claim
                :sources="draft.sources"
                :selected="claim === selected"
                :show-status="group.claims.some(({ status }) => status !== 'neutral')"
                @select="select(claim)"
              />
            </ul>
          </section>
          <section
            v-if="draft.status !== 'pending'"
            class="panel stack"
            aria-label="Decision"
          >
            <p>
              <StatusTag :status="draft.status" /> by {{ draft.decided_by }}<template v-if="draft.decided_at">
                on {{ formatDateTime(draft.decided_at) }}
              </template>
            </p>
            <p v-if="draft.reason">
              {{ draft.reason }}
            </p>
            <p v-if="draft.execution?.result">
              {{ draft.execution.result.summary }} <code v-if="draft.execution.result.reference">{{ draft.execution.result.reference }}</code>
            </p>
            <template v-if="draft.follow_ups.length">
              <h2>Since then</h2>
              <ul
                class="list"
                aria-label="Since then"
              >
                <li
                  v-for="item in draft.follow_ups"
                  :key="item.seen_at"
                >
                  {{ item.state }} <span class="muted">seen on {{ formatDateTime(item.seen_at) }}</span>
                </li>
              </ul>
            </template>
            <p
              v-if="draft.status === 'approved' && draft.execution?.status !== 'succeeded'"
              class="problem"
              role="alert"
            >
              The approval is saved, but the action did not finish{{ draft.execution?.error ? `: ${draft.execution.error}` : '' }}.
              It is not repeated, because part of it may have happened. Check it by hand.
            </p>
          </section>
          <DecisionPanel
            v-else-if="isReviewer"
            :on-approval="view.on_approval"
            :busy
            :problem
            :changed
            :usable
            @approve="approve(toSend)"
            @reject="reject"
          />
          <NewCasePanel
            v-if="draft.eval_case"
            :made="draft.eval_case"
            :workflow="draft.workflow"
          />
          <EvalCaseForm
            v-else-if="isReviewer && draft.correction_fields.length"
            :fields="draft.correction_fields"
            :busy
            :problem
            @make="makeEvalCase"
          />
        </div>
        <SourcePanel
          ref="source"
          class="text"
          :sources="draft.sources"
          :highlighted="selected?.sources ?? []"
          @back="back"
        />
      </div>
    </template>
  </div>
</template>

<style scoped>
.columns {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 1.25rem;
  align-items: start;
}

.text {
  position: sticky;
  top: 0.75rem;
  max-height: calc(100vh - 1.5rem);
  overflow-y: auto;
}

.list {
  padding: 0;
}

.warnings {
  border-color: var(--bad);
  background: var(--bad-soft);
}

.group {
  padding-inline: 0.375rem;
}

.group h2 {
  padding: 0 0.75rem 0.375rem;
}

.facts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(9rem, 1fr));
  gap: 0.75rem;
}

dt {
  color: var(--ink-2);
  font-size: 0.875rem;
}

dd {
  font-weight: 600;
}

@media (max-width: 60rem) {
  .columns {
    grid-template-columns: minmax(0, 1fr);
  }

  .text {
    position: static;
    max-height: none;
    overflow: visible;
  }
}
</style>
