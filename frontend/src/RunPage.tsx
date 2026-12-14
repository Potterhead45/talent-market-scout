import { ArrowRight, CircleHelp, Clock3, FileText, MapPin, Radar, Square, Target } from 'lucide-react'
import { useState } from 'react'
import type { FormEvent } from 'react'
import type { Clarification, Plan, Run } from './types'
import { busy } from './useWorkspace'
import { Badge, Card, DoneIcon, Empty, NextAction, Notice, PageTitle, Spinner, countries, day, human, number, statusLabel } from './ui'

export function PlanDetails({ plan }: { plan: Plan }) {
  return <>
    <dl className="data-list">
      {[['Role', plan.canonical_title], ['Location', plan.location], ['Country', countries[plan.country] ?? plan.country],
        ['Seniority', human(plan.seniority)], ['Work arrangement', human(plan.work_arrangement)],
        ['Employment type', human(plan.employment_type)], ['Search window', day(plan.start_date) + ' to ' + day(plan.end_date)],
        ['Target postings', number(plan.target_postings)]].map(([label, value]) =>
        <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
    </dl>
    {plan.title_variants.length > 0 && <p>Related titles: {plan.title_variants.join(', ')}</p>}
    {plan.assumptions.length > 0 && <ul className="body-list">{plan.assumptions.map((item, index) => <li key={index}>{item}</li>)}</ul>}
  </>
}

function ClarificationForm({ payload, pending, submit }: {
  payload: Clarification; pending: boolean; submit: (answers: string[]) => Promise<boolean>
}) {
  const [answers, setAnswers] = useState(() => payload.questions.map(() => ''))
  const [invalid, setInvalid] = useState(false)
  function setAnswer(index: number, value: string) {
    setAnswers((prior) => prior.map((item, position) => position === index ? value : item))
    setInvalid(false)
  }
  function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!answers.some((item) => item.trim())) {
      setInvalid(true)
      return
    }
    void submit(answers.map((item) => item.trim()))
  }
  return <Card className="clarification-card">
    <div className="card-header"><span className="icon-box"><CircleHelp size={22} aria-hidden="true" /></span>
      <div><h2>Clarify the hiring request</h2><p>These answers will help narrow the research scope.</p></div>
      <Badge tone="amber">Attempt {payload.attempt}</Badge>
    </div>
    <form onSubmit={send}>
      {payload.questions.map((question, index) => <div className="clarification-question" key={index}>
        <label htmlFor={'answer-' + index}>{question}</label>
        {payload.choices[index]?.length > 0 && <div className="answer-choices">
          {payload.choices[index].map((choice) => <button type="button" className="chip-button" key={choice}
            aria-pressed={answers[index] === choice} onClick={() => setAnswer(index, choice)}>{choice}</button>)}
        </div>}
        <input id={'answer-' + index} value={answers[index]} maxLength={700} placeholder="Type your answer"
          aria-invalid={invalid} onChange={(event) => setAnswer(index, event.target.value)} />
      </div>)}
      {invalid && <p className="error-text" role="alert">Enter at least one answer before continuing.</p>}
      <div className="form-footer"><span>Answers resume this same research session.</span>
        <button className="button primary" disabled={pending}>{pending ? 'Submitting…' : 'Continue research'}
          <ArrowRight size={17} aria-hidden="true" /></button></div>
    </form>
  </Card>
}

function Timeline({ run }: { run: Run }) {
  const lastByStage = new Map<string, Run['events'][number]>()
  run.events.forEach((event) => lastByStage.set(event.stage, event))
  return <Card>
    <div className="card-header compact"><span className="icon-box muted"><Radar size={19} aria-hidden="true" /></span>
      <div><h2>Research progress</h2><p>Updates from the active workflow.</p></div></div>
    {!lastByStage.size && <Spinner label="Starting the workflow…" />}
    <ol className="timeline" aria-label="Research stages">
      {Array.from(lastByStage.values()).map((event) => <li key={event.stage} aria-current={event.stage === run.stage ? 'step' : undefined}>
        {event.state === 'finished' ? <DoneIcon /> : <span className={`timeline-mark ${event.stage === run.stage ? 'active' : ''}`} aria-hidden="true">·</span>}
        <span>{event.label}</span>
        {event.state === 'finished' ? <span className="timeline-state">Done</span> :
          event.state === 'started' && event.stage === run.stage && busy(run) ? <span className="timeline-state">In progress</span> : null}
      </li>)}
    </ol>
  </Card>
}

export function RunPage({ run, pending, loading, resume, cancel, openReport, startNew }: {
  run: Run | null; pending: boolean; loading: boolean
  resume: (answers: string[]) => Promise<boolean>; cancel: () => Promise<boolean>
  openReport: () => void; startNew: () => void
}) {
  if (!run) return <><PageTitle title="Current research">Follow your research from intake to market brief.</PageTitle>
    {loading ? <Card><Spinner label="Recovering your research session…" /></Card> :
      <Empty title="No active research" description="Start a new request or try a synthetic example."
        action={<NextAction onClick={startNew}>New research</NextAction>} />}</>
  const active = busy(run)
  const done = run.report_available
  const counts = run.counts
  const statistics = [
    [run.mode === 'demo' ? 'Fixture requests' : 'Provider requests', counts.provider_requests],
    ['Retrieved', counts.raw_postings], ['Unique', counts.unique_postings], ['Relevant', counts.relevant_postings],
    ['Rejected', counts.rejected_postings], ['Analyzed', counts.analyzed_postings],
  ] as const
  return <>
    <div className="header-row">
      <PageTitle title={run.clarification ? 'Research clarification' : 'Current research'}>{run.request ?? 'Saved market brief'}</PageTitle>
      <div className="row-actions">
        <Badge tone={run.clarification || run.status === 'completed_with_limitations' ? 'amber' : 'teal'}>{statusLabel[run.status]}</Badge>
        {run.mode === 'demo' && <Badge>Synthetic demo</Badge>}
      </div>
    </div>
    {done && <div className="completion-banner"><FileText size={23} aria-hidden="true" /><div>
      <strong>Your market brief is ready</strong><p>Review the findings, limitations, and supporting evidence.</p>
    </div><NextAction onClick={openReport}>Open market brief</NextAction></div>}
    {run.error && <Notice title="Research could not finish" action={<NextAction onClick={startNew}>New research</NextAction>}>{run.error.message}</Notice>}
    {run.status === 'cancelled' && <Notice title="Research cancelled" action={<NextAction onClick={startNew}>New research</NextAction>}>
      The workflow stopped scheduling research work.</Notice>}
    {(run.clarification || active) && <div className="run-status-line">
      {active ? <Spinner label={run.status === 'cancelling' ? 'Waiting for in-flight work to finish…' :
        'Research is running. Provider requests may take time.'} /> : <span><Clock3 size={16} aria-hidden="true" /> Research is paused for your answer</span>}
      {run.status !== 'cancelling' && <button className="button secondary compact-button" type="button"
        onClick={() => void cancel()} disabled={pending}><Square size={13} aria-hidden="true" /> Cancel research</button>}
    </div>}
    <div className="research-grid run-grid">
      <div className="stack">
        {run.clarification && <ClarificationForm key={run.clarification.revision} pending={pending} payload={run.clarification} submit={resume} />}
        {!run.clarification && statistics.some(([, value]) => value !== null) && <Card className="run-stats">
          <h2>Evidence collected</h2><div className="run-stat-grid">{statistics.map(([label, value]) => <div key={label}>
            <span>{label}</span><strong>{number(value)}</strong>
          </div>)}</div>
          {counts.total_batches !== null && <p>Analysis batch {number(counts.current_batch)} of {number(counts.total_batches)}</p>}
        </Card>}
        <Timeline run={run} />
      </div>
      <aside className="stack">
        <Card><div className="card-header compact"><span className="icon-box muted"><MapPin size={18} aria-hidden="true" /></span><h2>Interpreted scope</h2></div>
          {run.plan ? <PlanDetails plan={run.plan} /> : run.criteria ? <dl className="data-list">
            <div><dt>Role</dt><dd>{run.criteria.role ?? 'Needs clarification'}</dd></div>
            <div><dt>Location</dt><dd>{run.criteria.location ?? 'Needs clarification'}</dd></div>
            <div><dt>Country</dt><dd>{countries[run.criteria.country ?? ''] ?? run.criteria.country ?? 'Unavailable'}</dd></div>
          </dl> : <p>The interpreted role and location appear after intake.</p>}
        </Card>
        {run.attempts.length > 0 && <Card><div className="card-header compact">
          <span className="icon-box muted"><Target size={18} aria-hidden="true" /></span><h2>Search attempts</h2></div>
          <ul className="plain-list">{run.attempts.map((attempt) => <li key={attempt.attempt}>
            <strong>Attempt {attempt.attempt}</strong> · {attempt.pages} {attempt.pages === 1 ? 'page' : 'pages'}
            <p>{attempt.reason}</p></li>)}</ul></Card>}
        {run.warnings.length > 0 && <Card><h2>Warnings</h2><ul className="body-list">
          {run.warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul></Card>}
      </aside>
    </div>
  </>
}
