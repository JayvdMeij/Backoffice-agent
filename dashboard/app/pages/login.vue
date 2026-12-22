<script setup lang="ts">
useHead({ title: 'Sign in' })

const { signIn, viewDemo } = useSession()
const { label, version, isDemo } = useBackendStatus()
const route = useRoute()

const username = ref('')
const password = ref('')
const problem = ref<string | null>(null)
const busy = ref(false)
// Until the page works, a click does nothing and typed text is lost. So wait until it does.
const ready = ref(false)
onMounted(() => {
  ready.value = true
})

async function submit(attempt: () => Promise<string | null>) {
  busy.value = true
  problem.value = await attempt()
  busy.value = false
  if (problem.value) {
    password.value = ''
    return
  }
  await navigateTo(safePath(route.query.next))
}
</script>

<template>
  <div class="login stack">
    <h1>{{ isDemo ? 'Draftline demo' : 'Sign in' }}</h1>
    <p>AI agents prepare back-office work. People approve it.</p>
    <p
      v-if="problem"
      class="problem"
      role="alert"
    >
      {{ problem }}
    </p>
    <section
      v-if="isDemo"
      class="panel stack"
      aria-label="Demo"
    >
      <p>
        This is a demo with fixed data. You can look at everything and change nothing.
        No account needed.
      </p>
      <button
        type="button"
        class="primary"
        :disabled="busy || !ready"
        @click="submit(viewDemo)"
      >
        {{ busy ? 'Opening the demo…' : 'View demo' }}
      </button>
    </section>
    <!-- The method keeps a password out of the address if someone submits before the page is ready. -->
    <form
      v-else
      class="panel stack"
      method="post"
      @submit.prevent="submit(() => signIn(username.trim(), password))"
    >
      <div>
        <label for="username">Username</label>
        <input
          id="username"
          v-model="username"
          name="username"
          autocomplete="username"
          autocapitalize="none"
          :disabled="!ready"
          required
        >
      </div>
      <div>
        <label for="password">Password</label>
        <input
          id="password"
          v-model="password"
          name="password"
          type="password"
          autocomplete="current-password"
          :disabled="!ready"
          required
        >
      </div>
      <button
        type="submit"
        class="primary"
        :disabled="busy || !ready"
      >
        Sign in
      </button>
    </form>
    <p class="muted">
      <span role="status">{{ label }}</span>
      <span v-if="version"> (version {{ version }})</span>
    </p>
  </div>
</template>

<style scoped>
.login {
  width: min(26rem, 100%);
  margin: 6vh auto 0;
  padding: 1.5rem 1rem;
}
</style>
