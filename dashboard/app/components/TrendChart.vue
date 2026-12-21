<script setup lang="ts">
import type { EvalRun } from '#shared/types/api'

const { runs } = defineProps<{ runs: EvalRun[] }>()

const WIDTH = 720
const HEIGHT = 220
const EDGE = { left: 0, right: 72, top: 28, bottom: 36 }
const TICKS = [0, 50, 100]

const y = (percent: number) => EDGE.top + (1 - percent / 100) * (HEIGHT - EDGE.top - EDGE.bottom)
const points = computed(() => runs.map((run, index) => ({
  run,
  percent: percentage(run.cases),
  // Runs are evenly spread: the order matters, not the hours between them.
  x: EDGE.left + 72 + (index / Math.max(1, runs.length - 1)) * (WIDTH - EDGE.left - EDGE.right - 72),
})))
const line = computed(() => points.value.map(({ x, percent }) => `${x},${y(percent)}`).join(' '))
const last = computed(() => points.value.at(-1))
const active = ref<number | null>(null)
const shown = computed(() => (active.value === null ? undefined : points.value[active.value]))
/** The tip moves from right to left of the point, so it never leaves the chart. */
const place = ({ x, percent }: { x: number, percent: number }) => ({
  left: `${(x / WIDTH) * 100}%`,
  top: `${(y(percent) / HEIGHT) * 100}%`,
  transform: `translate(${(-x / WIDTH) * 100}%, 1rem)`,
})
const describe = (run: EvalRun) => `${formatDateTime(run.created_at)}: ${run.cases.passed} of ${run.cases.total} passed, ${run.prompts.join(', ')}`
</script>

<template>
  <figure>
    <figcaption>
      Share of cases that passed. The set of cases grew over time, so not every step up is progress.
    </figcaption>
    <div class="plot">
      <svg
        :viewBox="`0 0 ${WIDTH} ${HEIGHT}`"
        role="group"
        aria-label="Share of cases that passed, per measurement"
      >
        <g
          v-for="tick in TICKS"
          :key="tick"
        >
          <line
            class="grid"
            :x1="EDGE.left"
            :x2="WIDTH - EDGE.right + 8"
            :y1="y(tick)"
            :y2="y(tick)"
          />
          <text
            :x="EDGE.left"
            :y="y(tick) - 6"
          >{{ tick }}%</text>
        </g>
        <polyline
          class="line"
          :points="line"
        />
        <g
          v-for="(point, index) in points"
          :key="point.run.name"
          tabindex="0"
          role="img"
          :aria-label="describe(point.run)"
          @mouseenter="active = index"
          @mouseleave="active = null"
          @focus="active = index"
          @blur="active = null"
        >
          <rect
            class="target"
            :x="point.x - 40"
            y="0"
            width="80"
            :height="HEIGHT"
          />
          <circle
            class="dot"
            :cx="point.x"
            :cy="y(point.percent)"
            :r="active === index ? 7 : 5"
          />
          <text
            :x="point.x"
            :y="HEIGHT - 8"
            text-anchor="middle"
          >{{ point.run.cases.total }} cases</text>
        </g>
        <text
          v-if="last"
          class="last"
          :x="last.x + 14"
          :y="y(last.percent) + 5"
        >{{ last.percent }}%</text>
      </svg>
      <p
        v-if="shown"
        class="tip"
        :style="place(shown)"
      >
        <strong>{{ shown.percent }}%</strong> {{ describe(shown.run) }}
      </p>
    </div>
  </figure>
</template>

<style scoped>
figure {
  margin: 0;
}

figcaption {
  color: var(--ink-2);
}

.plot {
  position: relative;
  max-width: 48rem;
}

svg {
  display: block;
  width: 100%;
  height: auto;
}

text {
  fill: var(--ink-2);
  font-size: 13px;
}

.last {
  fill: var(--ink);
  font-weight: 600;
}

.grid {
  stroke: var(--line);
}

.line {
  fill: none;
  stroke: var(--chart);
  stroke-linejoin: round;
  stroke-width: 2;
}

.dot {
  fill: var(--chart);
  stroke: var(--panel);
  stroke-width: 2;
}

.target {
  fill: transparent;
}

g:focus {
  outline: none;
}

g:focus-visible .dot {
  stroke: var(--ink);
}

.tip {
  position: absolute;
  z-index: 1;
  width: max-content;
  max-width: 13rem;
  padding: 0.375rem 0.625rem;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--panel);
  font-size: 0.875rem;
  pointer-events: none;
}

@media (max-width: 40rem) {
  text {
    font-size: 22px;
  }
}
</style>
