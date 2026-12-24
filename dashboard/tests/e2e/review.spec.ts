import type { Page } from '@playwright/test'
import { expect, test } from '@playwright/test'

const PASSWORD = 'only for browser tests'

async function signIn(page: Page, username: string) {
  await page.goto('/')
  await page.getByLabel('Username').fill(username)
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: 'Drafts' })).toBeVisible()
}

test('a visitor has to sign in, and then arrives where they wanted to go', async ({ page }) => {
  await page.goto('/runs')
  await expect(page.getByRole('status')).toHaveText('backend: ok')

  await page.getByLabel('Username').fill('vic')
  await page.getByLabel('Password').fill('not the password')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('alert')).toHaveText('Wrong username or password.')

  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: 'Runs' })).toBeVisible()
})

test('a reviewer checks a claim, rejects the draft and makes an eval case', async ({ page }) => {
  await signIn(page, 'rita')
  await page.getByRole('link', { name: /Oberes Prümtal/ }).click()
  await expect(page.getByRole('list', { name: 'Warnings' })).toContainText('tells an AI system')

  await page.getByRole('listitem').filter({ hasText: 'Our kind of work' })
    .getByRole('button', { name: 'Show in the source' }).click()
  const mark = page.getByLabel('Source text').locator('mark').first()
  await expect(mark).toBeInViewport()
  await expect(mark).toBeFocused()

  await page.getByRole('button', { name: 'Reject' }).click()
  const reject = page.getByRole('button', { name: 'Reject' })
  await expect(reject).toBeDisabled()
  await page.getByLabel('What is wrong with this draft?').fill('Civil works are clearly the main part.')
  await reject.click()
  await expect(page.getByLabel('Decision', { exact: true })).toContainText('Civil works are clearly the main part.')

  await page.getByLabel('No go').check()
  await page.getByLabel('Work we never do').check()
  await page.getByLabel('Yes').check()
  await page.getByRole('button', { name: 'Make eval case' }).click()

  const made = page.getByLabel('Eval case', { exact: true })
  await expect(made).toContainText('It fails with the answer you rejected, as it should.')
  await expect(made).toContainText('evals/tenders/cases/rejected-')
  await made.getByText('Show the case').click()
  await expect(made).toContainText('decision: no_go')

  await page.reload()
  await expect(made).toContainText('evals/tenders/cases/rejected-')
})

test('a reviewer approves, and the action happens right away', async ({ page }) => {
  await signIn(page, 'rita')
  await page.getByRole('link', { name: 'Raamcontract kleine pompstations' }).click()
  await expect(page.getByText('Nothing is sent to the buyer.')).toBeVisible()

  await page.getByRole('button', { name: 'Approve' }).click()

  await expect(page.getByLabel('Decision', { exact: true })).toContainText('Recorded no_go for 886473-2026')
  await expect(page.getByRole('button', { name: 'Approve' })).toHaveCount(0)
  await page.goto('/?status=approved')
  await expect(page.getByRole('link', { name: 'Raamcontract kleine pompstations' })).toBeVisible()
})

test('a lead shows who it is and what approving will do', async ({ page }) => {
  await signIn(page, 'rita')
  await page.getByRole('link', { name: /Bad Salzig/ }).click()
  await expect(page.getByLabel('Summary')).toContainText('KLAWA Anlagenbau GmbH')
  await expect(page.getByText('Saves KLAWA Anlagenbau GmbH as a lead in a file. Nothing goes to HubSpot.')).toBeVisible()

  await page.getByRole('button', { name: 'Approve' }).click()

  await expect(page.getByLabel('Decision', { exact: true })).toContainText('Saved the lead KLAWA Anlagenbau GmbH as a file')
})

test('a reply to an email shows what is known, and is saved without sending', async ({ page }) => {
  await signIn(page, 'rita')
  await page.getByRole('link', { name: 'Twee vragen' }).click()
  const reply = page.getByRole('textbox', { name: 'Reply' })
  await expect(reply).toHaveValue(/Wij zijn gecertificeerd voor ISO 9001/)
  await expect(page.getByText('The knowledge base does not answer this.')).toBeVisible()
  await expect(page.getByText('Nothing is sent.')).toBeVisible()

  await page.getByRole('button', { name: 'Approve' }).click()

  await expect(page.getByLabel('Decision', { exact: true })).toContainText('It was not sent')
  await expect(page.getByText('The reviewer changed this text.')).toHaveCount(0)
})

test('a reviewer changes a reply before approving it', async ({ page }) => {
  await signIn(page, 'rita')
  await page.getByRole('link', { name: 'Offerte 5 pompen' }).click()
  const reply = page.getByRole('textbox', { name: 'Reply' })
  await reply.fill('')
  await expect(page.getByRole('button', { name: 'Approve' })).toBeDisabled()
  await page.getByRole('button', { name: 'Undo changes' }).click()
  await expect(reply).toHaveValue(/Een collega van verkoop/)

  await reply.fill('Goedendag, ik bel u morgen.')
  await page.getByRole('button', { name: 'Approve with changes' }).click()

  await expect(page.getByLabel('Decision', { exact: true })).toContainText('It was not sent')
  await expect(page.getByRole('region', { name: 'Reply' })).toContainText('Goedendag, ik bel u morgen.')
  await page.getByText('What Draftline proposed').click()
  await expect(page.getByText('Een collega van verkoop')).toBeVisible()
  await expect(reply).toHaveCount(0)
})

test('a viewer can read everything and decide nothing', async ({ page }) => {
  await signIn(page, 'vic')
  await page.getByRole('link', { name: /rioolgemalen/ }).click()
  await expect(page.getByLabel('Source text')).toContainText('rioolgemalen')
  await expect(page.getByRole('button', { name: 'Approve' })).toHaveCount(0)

  // The buttons are only hidden. The backend is what refuses.
  const id = page.url().split('/').at(-1)
  const status = await page.evaluate(async path => (await fetch(path, { method: 'POST' })).status, `/api/drafts/${id}/approve`)
  expect(status).toBe(403)
})

test('evals and runs show how the system performs', async ({ page }) => {
  await signIn(page, 'vic')
  await page.getByRole('link', { name: 'Evals' }).click()
  await expect(page.getByRole('img', { name: /61 of 62 passed/ })).toBeVisible()
  await page.getByRole('row', { name: /61 of 62/ }).getByRole('link').click()
  await expect(page.getByRole('heading', { name: 'liege-airport-fuel-depot' })).toBeVisible()

  await page.getByRole('link', { name: 'Runs' }).click()
  await page.getByRole('row', { name: /Tenders/ }).first().getByRole('link').click()
  await expect(page.getByText('Answer of the model')).toBeVisible()
})

test('signing out ends the session', async ({ page }) => {
  await signIn(page, 'vic')
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByLabel('Password')).toBeVisible()

  await page.goto('/evals')
  await expect(page.getByLabel('Password')).toBeVisible()
})

test('another site cannot make a change', async ({ request }) => {
  const answer = await request.post('/api/login', { data: {}, headers: { Origin: 'https://evil.example' } })

  expect(answer.status()).toBe(403)
})

test('checking a claim works with only a keyboard', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByLabel('Username')).toBeEnabled()
  await page.getByLabel('Username').focus()
  await page.keyboard.type('rita')
  await page.keyboard.press('Tab')
  await page.keyboard.type(PASSWORD)
  await page.keyboard.press('Enter')

  await page.getByRole('link', { name: /rioolgemalen/ }).focus()
  await page.keyboard.press('Enter')
  const show = page.getByRole('button', { name: 'Show in the source' }).first()
  await show.focus()
  await page.keyboard.press('Enter')
  await expect(page.locator('mark').first()).toBeFocused()

  await page.getByRole('button', { name: 'Back to the claim' }).focus()
  await page.keyboard.press('Enter')
  await expect(show).toBeFocused()
})
