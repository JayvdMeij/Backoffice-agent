import withNuxt from './.nuxt/eslint.config.mjs'

export default withNuxt({
  rules: {
    '@typescript-eslint/no-explicit-any': 'error',
    // Source text comes from outsiders. It must never become HTML.
    'vue/no-v-html': 'error',
  },
})
