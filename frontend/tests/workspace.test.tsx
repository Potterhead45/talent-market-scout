import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import App from '../src/App'
import { api, ApiError } from '../src/api'
import { Research } from '../src/Research'
import { RunPage } from '../src/RunPage'
import type { Capabilities, Run } from '../src/types'

const capabilities: Capabilities = { demo_enabled: true, report_import_enabled: true, live_enabled: false, live_markets: [], session_ttl_minutes: 45,
  limits: { target_postings: 100, max_provider_calls: 12, max_analysis_calls: 20 } }

const paused: Run = {
  id: '11111111-1111-4111-a111-111111111111', mode: 'demo', request: 'Engineer, Texas', status: 'awaiting_clarification',
  updated_at: '2026-12-14T00:00:00Z', stage: 'clarification', criteria: null, plan: null,
  clarification: { revision: '22222222-2222-4222-a222-222222222222', attempt: 1,
    questions: ['Which specialty?'], choices: { 0: ['Mechanical Engineer'] } },
  counts: { provider_requests: null, raw_postings: null, unique_postings: null, relevant_postings: null,
    rejected_postings: null, current_batch: null, total_batches: null, analyzed_postings: null },
  attempts: [], events: [{ sequence: 1, stage: 'intake', label: 'Understanding the hiring request', state: 'finished' },
    { sequence: 2, stage: 'clarification', label: 'Waiting for clarification', state: 'waiting' }],
  report_available: false, warnings: [], error: null,
}

describe('recruiter controls', () => {
  it('validates intake, disables live mode, and submits bounded options', async () => {
    const user = userEvent.setup()
    const start = vi.fn().mockResolvedValue(true)
    render(<Research capabilities={capabilities} examples={[]} pending={false} start={start} openExamples={() => {}} />)
    await user.click(screen.getByRole('button', { name: 'Start research' }))
    expect(screen.getByText('Enter a hiring request with at least three characters.')).toBeVisible()
    expect(start).not.toHaveBeenCalled()
    expect(screen.getByRole('radio', { name: /live research/i })).toBeDisabled()
    await user.type(screen.getByLabelText('What are you hiring for?'), 'Data Analyst, Bangalore')
    await user.click(screen.getByText('Advanced settings'))
    await user.type(screen.getByLabelText('Target postings'), '24')
    await user.click(screen.getByRole('button', { name: 'Start research' }))
    expect(start).toHaveBeenCalledWith(expect.objectContaining({ request: 'Data Analyst, Bangalore', mode: 'demo', target_postings: 24 }))
  })

  it('shows actual progress, supports editable choices, and blocks empty clarification', async () => {
    const user = userEvent.setup()
    const resume = vi.fn().mockResolvedValue(true)
    render(<RunPage run={paused} pending={false} loading={false} resume={resume}
      cancel={vi.fn()} openReport={vi.fn()} startNew={vi.fn()} />)
    expect(screen.getByRole('list', { name: 'Research stages' })).toHaveTextContent('Waiting for clarification')
    expect(screen.getByText('Synthetic demo')).toBeVisible()
    await user.click(screen.getByRole('button', { name: 'Continue research' }))
    expect(screen.getByRole('alert')).toHaveTextContent('Enter at least one answer')
    await user.click(screen.getByRole('button', { name: 'Mechanical Engineer' }))
    expect(screen.getByLabelText('Which specialty?')).toHaveValue('Mechanical Engineer')
    await user.type(screen.getByLabelText('Which specialty?'), ', mid-level')
    await user.click(screen.getByRole('button', { name: 'Continue research' }))
    expect(resume).toHaveBeenCalledWith(['Mechanical Engineer, mid-level'])
  })

  it('reports a sanitized API error and reconnects on request', async () => {
    sessionStorage.clear()
    const boot = vi.spyOn(api, 'capabilities').mockRejectedValueOnce(new ApiError('Backend unavailable', 0)).mockResolvedValue(capabilities)
    const catalog = vi.spyOn(api, 'examples').mockResolvedValue([])
    try {
      render(<App />)
      expect(await screen.findByRole('alert')).toHaveTextContent('Backend unavailable')
      await userEvent.click(screen.getByRole('button', { name: 'Retry connection' }))
      expect(boot).toHaveBeenCalledTimes(2)
      expect(screen.getByRole('button', { name: 'Start research' })).toBeEnabled()
    } finally {
      boot.mockRestore()
      catalog.mockRestore()
    }
  })

  it('omits local report imports in the public workspace', async () => {
    sessionStorage.clear()
    const boot = vi.spyOn(api, 'capabilities').mockResolvedValue({ ...capabilities, report_import_enabled: false })
    const catalog = vi.spyOn(api, 'examples').mockResolvedValue([])
    const scroll = vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
    try {
      render(<App />)
      const user = userEvent.setup()
      await user.click(screen.getByRole('button', { name: /^Examples$/ }))
      expect(await screen.findByRole('heading', { name: 'Synthetic examples' })).toBeVisible()
      expect(screen.queryByLabelText('Import a saved brief')).not.toBeInTheDocument()
      await user.click(screen.getByRole('button', { name: /^Market brief$/ }))
      expect(screen.getByText('Complete a synthetic research run to open its brief.')).toBeVisible()
      expect(screen.queryByLabelText('Import a saved brief')).not.toBeInTheDocument()
    } finally {
      boot.mockRestore()
      catalog.mockRestore()
      scroll.mockRestore()
    }
  })
})
