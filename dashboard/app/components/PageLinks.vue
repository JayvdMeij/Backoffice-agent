<script setup lang="ts">
const { page, total, pageSize } = defineProps<{ page: number, total: number, pageSize: number }>()

const route = useRoute()
const pages = computed(() => Math.max(1, Math.ceil(total / pageSize)))
const to = (number: number) => ({ path: route.path, query: { ...route.query, page: number } })
</script>

<template>
  <nav
    v-if="pages > 1"
    class="row"
    aria-label="Pages"
  >
    <NuxtLink
      v-if="page > 1"
      :to="to(page - 1)"
    >
      Newer
    </NuxtLink>
    <span class="muted">Page {{ page }} of {{ pages }}</span>
    <NuxtLink
      v-if="page < pages"
      :to="to(page + 1)"
    >
      Older
    </NuxtLink>
  </nav>
</template>
