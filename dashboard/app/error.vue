<script setup lang="ts">
import type { NuxtError } from '#app'

const { error } = defineProps<{ error: NuxtError }>()
const missing = computed(() => error.statusCode === 404)
</script>

<template>
  <main class="page narrow">
    <h1>{{ missing ? 'This page does not exist' : 'This page cannot be shown' }}</h1>
    <p>{{ missing ? 'The link may be old, or mistyped.' : 'The backend may be down. Try again in a moment.' }}</p>
    <p>
      <a href="/">Go to the drafts</a>
    </p>
  </main>
</template>
