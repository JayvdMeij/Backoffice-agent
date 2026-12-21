import { expect, test } from '@playwright/test'

test('the start page shows that the backend is reachable', async ({ page }) => {
  await page.goto('/')

  await expect(page.getByRole('heading', { name: 'Draftline' })).toBeVisible()
  await expect(page.getByRole('status')).toHaveText('backend: ok')
})
