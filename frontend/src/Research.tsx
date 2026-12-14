import { ArrowRight, Building2, CircleHelp, ClipboardCheck, FlaskConical, Globe2, ListFilter, Play, ScanSearch, ShieldCheck, SlidersHorizontal } from 'lucide-react'
import { useState } from 'react'
import type { FormEvent } from 'react'
import type { Capabilities, Example, StartRequest } from './types'
import { Badge, Card, PageTitle, countries } from './ui'

interface ResearchProps {
  capabilities: Capabilities | null
  examples: Example[]
  pending: boolean
  start: (body: StartRequest) => Promise<boolean>
  openExamples: () => void
}

const workflow = [
  { icon: CircleHelp, title: 'Scope the role', text: 'Scout checks the role and location, and asks for details if needed.' },
  { icon: ScanSearch, title: 'Gather evidence', text: 'Searches run within the approved market and request limits.' },
  { icon: ClipboardCheck, title: 'Build the brief', text: 'Review compensation, skills, recommendations, and their sources.' },
]

export function Research({ capabilities, examples, pending, start, openExamples }: ResearchProps) {
  const [request, setRequest] = useState('')
  const [mode, setMode] = useState<'demo' | 'live'>('demo')
  const [target, setTarget] = useState('')
  const [provider, setProvider] = useState('')
  const [analysis, setAnalysis] = useState('')
  const [invalid, setInvalid] = useState(false)
  const limits = capabilities?.limits
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (request.trim().length < 3) {
      setInvalid(true)
      return
    }
    if (!event.currentTarget.reportValidity()) return
    void start({ request: request.trim(), mode, target_postings: target ? Number(target) : undefined,
      max_provider_calls: provider ? Number(provider) : undefined, max_analysis_calls: analysis ? Number(analysis) : undefined })
  }
  const suggestions = examples.filter((item) => item.id !== 'zero-evidence')
  return <>
    <PageTitle title="New research">Describe the role you’re hiring for and build an evidence-backed market brief.</PageTitle>
    <div className="research-grid">
      <Card className="intake">
        <div className="card-header">
          <span className="icon-box"><ScanSearch size={22} aria-hidden="true" /></span>
          <div><h2>Hiring request</h2><p>Start with a job title and a city or region.</p></div>
        </div>
        <form onSubmit={submit}>
          <label htmlFor="hiring-request">What are you hiring for?</label>
          <textarea id="hiring-request" value={request} maxLength={1600} rows={5}
            aria-invalid={invalid} aria-describedby={invalid ? 'request-error' : 'request-hint'}
            placeholder="e.g. Data Analyst, Bangalore, with experience in SQL and dashboarding"
            onChange={(event) => { setRequest(event.target.value); setInvalid(false) }} />
          <div className="field-foot"><span id={invalid ? 'request-error' : 'request-hint'} className={invalid ? 'error-text' : ''}>
            {invalid ? 'Enter a hiring request with at least three characters.' : 'You can include seniority, work arrangement, or preferred skills.'}
          </span><span>{request.length}/1,600</span></div>
          <div className="suggestions"><span>Try an example</span>
            <div>{suggestions.map((item) => <button type="button" className="chip-button" key={item.id}
              onClick={() => { setRequest(item.request); setInvalid(false) }}>{item.request}</button>)}</div>
          </div>
          <fieldset className="run-modes">
            <legend>Research mode</legend>
            <div className="mode-grid">
              <label className={mode === 'demo' ? 'mode selected' : 'mode'}>
                <input type="radio" name="mode" checked={mode === 'demo'} onChange={() => setMode('demo')} />
                <FlaskConical aria-hidden="true" size={18} /><span><strong>Synthetic demo</strong><small>Fictional listings · no API usage</small></span>
              </label>
              <label className={mode === 'live' ? 'mode selected' : 'mode'}>
                <input type="radio" name="mode" disabled={!capabilities?.live_enabled} checked={mode === 'live'} onChange={() => setMode('live')} />
                <Globe2 aria-hidden="true" size={18} /><span><strong>Live research</strong><small>{capabilities?.live_enabled ? 'Search configured providers' : 'Disabled on this server'}</small></span>
              </label>
            </div>
          </fieldset>
          <details className="advanced">
            <summary><SlidersHorizontal size={16} aria-hidden="true" /> Advanced settings</summary>
            <div className="advanced-grid">
              <label>Target postings<input type="number" min={1} max={limits?.target_postings ?? 100} value={target} onChange={(e) => setTarget(e.target.value)} placeholder="Server default" /></label>
              <label>Provider request limit<input type="number" min={1} max={limits?.max_provider_calls ?? 12} value={provider} onChange={(e) => setProvider(e.target.value)} placeholder="Server default" /></label>
              <label>Analysis request limit<input type="number" min={0} max={limits?.max_analysis_calls ?? 20} value={analysis} onChange={(e) => setAnalysis(e.target.value)} placeholder="Server default" /></label>
            </div>
          </details>
          <div className="form-footer">
            <span><ShieldCheck size={15} aria-hidden="true" /> Private to this browser session</span>
            <button className="button primary" disabled={pending || !capabilities}>
              <Play size={16} aria-hidden="true" />{pending ? 'Starting research…' : 'Start research'}
            </button>
          </div>
        </form>
      </Card>
      <aside className="research-aside" aria-label="Research guidance">
        <Card>
          <div className="card-header compact"><span className="icon-box muted"><ListFilter size={19} aria-hidden="true" /></span><h2>How research works</h2></div>
          <ol className="steps">{workflow.map(({ icon: Icon, title, text }) => <li key={title}>
            <span><Icon size={17} aria-hidden="true" /></span><div><strong>{title}</strong><p>{text}</p></div>
          </li>)}</ol>
        </Card>
        <Card className="market-card">
          <div className="card-header compact"><span className="icon-box muted"><Building2 size={18} aria-hidden="true" /></span><h2>Provider coverage</h2></div>
          <div className="market-tags">{['IN', 'US'].map((market) => <Badge key={market} tone="neutral">{countries[market]}</Badge>)}</div>
          <p>The connector supports India and the US. {capabilities?.live_enabled
            ? 'Live access is configured for ' + capabilities.live_markets.map((code) => countries[code] ?? code).join(' and ') + '.'
            : 'Try a synthetic example to explore the workflow.'}</p>
          <button className="text-button" type="button" onClick={openExamples}>Browse examples <ArrowRight size={15} aria-hidden="true" /></button>
        </Card>
      </aside>
    </div>
  </>
}
