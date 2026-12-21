<script setup lang="ts">
const { label, version } = useBackendStatus()
</script>

<template>
  <main>
    <h1>Draftline</h1>
    <p>AI agents prepare back-office work. Humans approve it.</p>
    <p role="status">
      {{ label }}
    </p>
    <p v-if="version">
      Version {{ version }}
    </p>
  </main>
</template>
