export default defineNuxtConfig({
  modules: ['@nuxt/eslint'],
  devtools: { enabled: false },
  app: {
    head: {
      titleTemplate: '%s · Draftline',
      htmlAttrs: { lang: 'en' },
    },
  },
  css: ['~/assets/main.css'],
  runtimeConfig: {
    // Server only. Override with NUXT_BACKEND_URL.
    backendUrl: 'http://127.0.0.1:8000',
    // Server only. True when a proxy in front of us adds the address of the visitor.
    behindProxy: false,
    // Server only. Known here, so the page is right while the backend is still waking up.
    demo: false,
  },
  compatibilityDate: '2026-12-01',
  typescript: {
    strict: true,
  },
  telemetry: false,
  eslint: {
    config: {
      stylistic: true,
    },
  },
})
