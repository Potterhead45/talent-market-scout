import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'
import { mkdir, readFile } from 'node:fs/promises'
import { resolve } from 'node:path'

async function screenshot(page: Page, name: string) {
  if (!process.env.SCOUT_SCREENSHOTS_DIR) return
  const directory = resolve(process.env.SCOUT_SCREENSHOTS_DIR)
  await mkdir(directory, { recursive: true })
  await page.screenshot({ path: resolve(directory, name), fullPage: true, animations: 'disabled' })
}

async function noOverflow(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width)
}

function observe(page: Page) {
  const problems: string[] = []
  page.on('pageerror', (error) => problems.push(error.message))
  page.on('console', (message) => { if (message.type() === 'error') problems.push(message.text()) })
  page.on('response', (response) => { if (response.status() >= 400) problems.push(response.url()) })
  return problems
}

async function fillRequest(page: Page, request: string) {
  await page.getByLabel('What are you hiring for?').fill(request)
  await page.getByRole('button', { name: 'Start research', exact: true }).click()
}

test('desktop Bangalore reaches a brief, inspects evidence and downloads both formats', async ({ page }) => {
  const problems = observe(page)
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'New research' })).toBeVisible()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: 'Skip to content' })).toBeFocused()
  await expect(page.getByRole('button', { name: 'Start research', exact: true })).toBeEnabled()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('main')).toBeFocused()
  await screenshot(page, '01-new-research.png')
  await fillRequest(page, 'Data Analyst, Bangalore')
  await expect(page.getByRole('heading', { name: 'Research progress' })).toBeVisible()
  await expect(page.getByText('Validated and deduplicated retrieved postings')).toBeVisible()
  await screenshot(page, '03-research-progress.png')
  await page.getByRole('button', { name: 'Open market brief' }).click()
  await expect(page.getByRole('heading', { name: 'Executive summary' })).toBeVisible()
  await expect(page.getByText('Synthetic demo', { exact: true })).toBeVisible()
  await noOverflow(page)
  await screenshot(page, '04-market-brief.png')
  await page.getByRole('button', { name: 'Compensation', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Comparable salary groups' })).toBeVisible()
  await expect(page.getByRole('columnheader', { name: 'Annual median' })).toBeVisible()
  await screenshot(page, '05-compensation.png')
  await page.getByRole('button', { name: 'Skills', exact: true }).click()
  const chart = page.getByRole('heading', { name: 'Observed skill mentions' })
  await expect(chart).toBeVisible()
  await page.getByText('Chart data', { exact: true }).click()
  await expect(page.getByRole('region', { name: 'Observed skill mentions' })).toBeVisible()
  await screenshot(page, '08-skills.png')
  const evidence = page.getByRole('button', { name: 'View evidence E001', exact: true }).first()
  await evidence.click()
  await expect(page.getByRole('dialog', { name: 'Evidence E001' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Close evidence' })).toBeFocused()
  await screenshot(page, '06-evidence.png')
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(evidence).toBeFocused()
  for (const [label, extension] of [['JSON', 'json'], ['Markdown', 'md']]) {
    const download = page.waitForEvent('download')
    await page.getByRole('button', { name: label, exact: true }).click()
    const file = await download
    expect(file.suggestedFilename()).toMatch(new RegExp('^market-brief-[a-z0-9-]+\\.' + extension + '$'))
    const content = await readFile((await file.path())!, 'utf8')
    if (extension === 'json') expect(JSON.parse(content).search_plan.canonical_title).toBe('Data Analyst')
    else expect(content).toContain('E001')
  }
  await test.step('exercise the report at laptop width', async () => {
    await page.setViewportSize({ width: 1024, height: 800 })
    await noOverflow(page)
    await expect(chart).toBeVisible()
    await page.getByRole('button', { name: 'Methodology', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Methodology', exact: true })).toBeVisible()
  })
  expect(problems).toEqual([])
})

test('Texas pauses, survives refresh and resumes with the selected specialty', async ({ page }) => {
  const problems = observe(page)
  await page.goto('/')
  await fillRequest(page, 'Engineer, Texas')
  await expect(page.getByRole('heading', { name: 'Research clarification' })).toBeVisible()
  const id = await page.evaluate(() => Object.values(sessionStorage)[0])
  expect(id).toMatch(/^[a-f0-9-]{36}$/)
  await screenshot(page, '02-clarification.png')
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Research clarification' })).toBeVisible()
  await page.getByRole('button', { name: 'Continue research' }).click()
  await expect(page.getByRole('alert')).toContainText('Enter at least one answer')
  await page.getByRole('button', { name: 'Mechanical Engineer', exact: true }).click()
  await page.getByRole('button', { name: 'Continue research' }).click()
  await page.getByRole('button', { name: 'Open market brief' }).click()
  await expect(page.getByRole('heading', { name: 'Mechanical Engineer' })).toBeVisible()
  await expect(page.getByText('Texas, United States', { exact: true })).toBeVisible()
  expect(await page.evaluate(() => Object.values(sessionStorage)[0])).toBe(id)
  expect(problems).toEqual([])
})

test('mobile navigation opens a zero-evidence brief and shows meaningful empty states', async ({ page }) => {
  const problems = observe(page)
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await page.getByRole('button', { name: 'Open navigation' }).click()
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Examples' }).click()
  const example = page.locator('section, article, .example-card').filter({ has: page.getByRole('heading', { name: 'Limited evidence' }) })
  await example.getByRole('button', { name: 'Run example' }).click()
  await page.getByRole('button', { name: 'Open market brief' }).click()
  await expect(page.getByRole('heading', { name: 'Executive summary' })).toBeVisible()
  await expect(page.getByText('Insufficient evidence', { exact: true }).first()).toBeVisible()
  await noOverflow(page)
  await screenshot(page, '07-mobile.png')
  await page.getByRole('button', { name: 'Compensation', exact: true }).click()
  await expect(page.getByText('No comparable annual compensation is available in this sample.')).toBeVisible()
  await noOverflow(page)
  await page.getByRole('button', { name: 'Run notes', exact: true }).click()
  await page.getByText('Search attempts and broadening', { exact: true }).click()
  const firstAttempt = page.getByRole('region', { name: 'Executed searches for attempt 1' })
  await expect(firstAttempt).toBeVisible()
  await expect(firstAttempt.getByRole('columnheader', { name: 'Provider total' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Executed searches for attempt 3' })).toBeVisible()
  await page.getByText('Eligibility reasons', { exact: true }).click()
  await expect(page.getByText('No uncertain postings recorded.')).toBeVisible()
  await noOverflow(page)
  if (process.env.SCOUT_SCREENSHOTS_DIR) {
    await page.setViewportSize({ width: 1440, height: 1000 })
    await page.evaluate(() => window.scrollTo(0, 0))
    await screenshot(page, '09-run-notes.png')
  }
  expect(problems).toEqual([])
})

test('imports a validated fictional saved brief without provider usage', async ({ page }) => {
  const path = resolve('../docs/examples/bangalore-analyst.json')
  const original = JSON.parse(await readFile(path, 'utf8'))
  const problems = observe(page)
  await page.goto('/')
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Examples' }).click()
  const imported = page.waitForResponse((response) => response.url().endsWith('/api/reports/import'))
  await page.getByLabel('Import a saved brief').setInputFiles(path)
  const snapshot = await (await imported).json()
  expect(snapshot.counts.provider_requests).toBe(0)
  expect(original.data_origin).toBe('synthetic')
  await expect(page.getByRole('heading', { name: 'Executive summary' })).toBeVisible()
  await expect(page.getByText('Synthetic demo', { exact: true })).toBeVisible()
  const metrics = original.demand.metrics
  for (const [title, count] of [['Relevant postings', metrics.relevant_unique_count],
    ['Distinct employers', metrics.distinct_employers], ['Analyzed postings', metrics.successfully_analyzed_count]]) {
    await expect(page.locator('.kpi').filter({ hasText: title }).locator('strong')).toHaveText(String(count))
  }
  await page.getByRole('button', { name: 'Hiring demand', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Publication and update timestamps' })).toBeVisible()
  await page.getByRole('button', { name: 'Compensation', exact: true }).click()
  await expect(page.getByRole('columnheader', { name: 'Annual median' })).toBeVisible()
  await page.getByRole('button', { name: 'Skills', exact: true }).click()
  await expect(page.locator('.rank')).toHaveCount(original.skills.ranked.length)
  await page.getByRole('button', { name: 'Run notes', exact: true }).click()
  await expect(page.getByText('The figures below reflect the original run when available.', { exact: false })).toBeVisible()
  await page.getByText('Search attempts and broadening', { exact: true }).click()
  await expect(page.getByRole('region', { name: 'Executed searches for attempt 1' })).toBeVisible()
  await page.getByRole('button', { name: 'View evidence E001', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: 'Evidence E001' })
  await expect(dialog).toBeVisible()
  const reference = original.evidence_references[0]
  expect(reference).toBeTruthy()
  expect((await dialog.locator('dd').allTextContents()).includes(reference.source_id)).toBe(true)
  await expect(dialog.getByText(reference.provider, { exact: true })).toBeVisible()
  await expect(dialog.getByRole('link', { name: 'Open original source' })).toHaveAttribute('href', /^https:\/\/talent-scout\.example\//)
  expect(problems).toEqual([])
})
