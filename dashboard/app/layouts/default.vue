<script setup lang="ts">
const { user, signOut } = useSession()
</script>

<template>
  <div>
    <a
      class="skip"
      href="#content"
    >Skip to content</a>
    <header class="bar">
      <NuxtLink
        class="brand"
        to="/"
      >
        Draftline
      </NuxtLink>
      <nav
        v-if="user"
        aria-label="Main"
      >
        <NuxtLink
          to="/"
          :class="{ 'router-link-active': $route.path.startsWith('/drafts') }"
        >
          Drafts
        </NuxtLink>
        <NuxtLink to="/evals">
          Evals
        </NuxtLink>
        <NuxtLink to="/runs">
          Runs
        </NuxtLink>
      </nav>
      <div
        v-if="user"
        class="who"
      >
        <span>{{ user.username }} <span class="muted">({{ user.role }})</span></span>
        <button
          type="button"
          class="quiet"
          @click="signOut"
        >
          Sign out
        </button>
      </div>
    </header>
    <main id="content">
      <slot />
    </main>
  </div>
</template>

<style scoped>
.bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.25rem 1.5rem;
  padding: 0.625rem var(--gutter);
  border-bottom: 1px solid var(--line);
  background: var(--panel);
}

.brand {
  color: var(--ink);
  font-weight: 650;
  text-decoration: none;
}

nav {
  display: flex;
  gap: 0.25rem;
}

nav a {
  padding: 0.375rem 0.625rem;
  border-radius: var(--radius);
  color: var(--ink-2);
  text-decoration: none;
}

nav a:hover {
  color: var(--ink);
  background: var(--sunken);
}

nav a.router-link-active {
  color: var(--accent);
  background: var(--accent-soft);
}

.who {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  margin-left: auto;
}

.skip {
  position: absolute;
  left: -999px;
}

.skip:focus {
  left: var(--gutter);
  top: 0.5rem;
  z-index: 2;
  padding: 0.5rem 0.75rem;
  background: var(--panel);
}
</style>
