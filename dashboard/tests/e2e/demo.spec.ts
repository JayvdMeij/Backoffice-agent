import { expect, test } from '@playwright/test'

test('a visitor looks around the demo without an account and changes nothing', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByLabel('Password')).toHaveCount(0)
  await page.getByRole('button', { name: 'View demo' }).click()

  await page.getByRole('link', { name: /Oberes Prümtal/ }).click()
  await expect(page.getByRole('list', { name: 'Warnings' })).toContainText('tells an AI system')
  await expect(page.getByRole('button', { name: 'Approve' })).toHaveCount(0)

  // The buttons are only hidden. The backend is what refuses.
  const id = page.url().split('/').at(-1)
  const status = await page.evaluate(async path => (await fetch(path, { method: 'POST' })).status, `/api/drafts/${id}/approve`)
  expect(status).toBe(403)
})

test('the demo also shows decisions, evals and runs', async ({ page }) => {
  await page.goto('/?status=rejected')
  await page.getByRole('button', { name: 'View demo' }).click()
  await page.getByRole('table').getByRole('link').first().click()
  await expect(page.getByLabel('Decision', { exact: true })).toContainText('These pumps are for fuel.')

  await page.getByRole('link', { name: 'Evals' }).click()
  await expect(page.getByRole('img', { name: /61 of 62 passed/ })).toBeVisible()
  await page.getByRole('link', { name: 'Runs' }).click()
  await expect(page.getByRole('row', { name: /Tenders/ }).first()).toBeVisible()
})
