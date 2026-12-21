<script setup lang="ts">
useHead({ title: 'Sign in' })

const { signIn } = useSession()
const { label, version } = useBackendStatus()
const route = useRoute()

const username = ref('')
const password = ref('')
const problem = ref<string | null>(null)
const busy = ref(false)

async function submit() {
  busy.value = true
  problem.value = await signIn(username.value.trim(), password.value)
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
    <h1>Sign in</h1>
    <p>AI agents prepare back-office work. People approve it.</p>
    <!-- The method keeps a password out of the address if someone submits before the page is ready. -->
    <form
      class="panel stack"
      method="post"
      @submit.prevent="submit"
    >
      <p
        v-if="problem"
        class="problem"
        role="alert"
      >
        {{ problem }}
      </p>
      <div>
        <label for="username">Username</label>
        <input
          id="username"
          v-model="username"
          name="username"
          autocomplete="username"
          autocapitalize="none"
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
          required
        >
      </div>
      <button
        type="submit"
        class="primary"
        :disabled="busy"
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
