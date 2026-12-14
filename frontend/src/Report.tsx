import { ArrowDownToLine, ArrowRight, BarChart3, CalendarDays, FileText, FlaskConical, Landmark,
  Link2, ListChecks, MapPin, ScanSearch, Target, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { Distribution, Insight, MarketBrief, Reference, Run, SalaryGroup, SalaryObservation } from './types'
import { Badge, Card, ConfidenceBadge, countries, day, human, money, number, percent, timestamp } from './ui'
import { PlanDetails } from './RunPage'

const tabs = ['Overview', 'Hiring demand', 'Compensation', 'Skills', 'Recommendations', 'Run notes'] as const
type Tab = typeof tabs[number]

function DataTable({ title, headers, rows }: { title: string; headers: string[]; rows: ReactNode[][] }) {
  return <div className="table-wrap" tabIndex={0} role="region" aria-label={title}>
    <table><thead><tr>{headers.map((header) => <th scope="col" key={header}>{header}</th>)}</tr></thead>
      <tbody>{rows.map((row, index) => <tr key={index}>{row.map((cell, column) => column === 0
        ? <th scope="row" key={column}>{cell}</th> : <td key={column}>{cell}</td>)}</tr>)}</tbody></table>
  </div>
}

function Links({ ids, lookup, open }: {
  ids: string[]; lookup: Map<string, Reference>; open: (source: Reference) => void
}) {
  const references = [...new Set(ids)].map((id) => lookup.get(id)).filter((entry): entry is Reference => !!entry)
  if (!references.length) return null
  const buttons = (items: Reference[]) => items.map((source) => <button type="button" className="evidence-link" key={source.evidence_id}
    onClick={() => open(source)} aria-label={'View evidence ' + source.label}>{source.label}</button>)
  return <div className="evidence-links">{buttons(references.slice(0, 5))}
    {references.length > 5 && <details className="extra-evidence"><summary>+{references.length - 5} sources</summary>
      <div>{buttons(references.slice(5))}</div></details>}
  </div>
}

function safeLink(value: string | null) {
  if (!value) return null
  try {
    const url = new URL(value)
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password ||
        ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname) || url.hostname.endsWith('.local')) return null
    if ([...url.searchParams.keys()].some((key) =>
      ['api_key', 'apikey', 'key', 'token', 'access_token', 'auth_token', 'password', 'authorization', 'secret']
        .includes(key.toLowerCase().replaceAll('-', '_')))) return null
    return url.href
  } catch { return null }
}

function EvidenceDialog({ source, report, close }: { source: Reference; report: MarketBrief; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const closeButton = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    const element = dialog.current
    const previous = document.activeElement
    if (element && !element.open) element.showModal()
    closeButton.current?.focus()
    return () => {
      if (element?.open) element.close()
      if (previous instanceof HTMLElement) previous.focus()
    }
  }, [])
  const supported = report.skills.ranked.flatMap((skill) => skill.frequency.evidence.filter((row) =>
    row.evidence_id === source.evidence_id).map((row) => ({ phrase: skill.frequency.name, excerpt: row.support })))
  const context = report.skills.contextual_evidence.filter((row) => row.evidence_id === source.evidence_id)
  const href = safeLink(source.source_url)
  const sections = [
    ['Executive summary', report.executive_summary.flatMap((row) => row.evidence_ids)],
    ['Hiring demand', report.demand.insight.evidence_ids], ['Compensation', report.compensation.insight.evidence_ids],
    ['Recommendations', [report.recommendations.title, report.recommendations.salary,
      ...report.recommendations.potential_core, ...report.recommendations.optional,
      ...report.recommendations.confirm_with_hiring_manager, ...report.recommendations.strategy].flatMap((row) => row.rationale.evidence_ids)],
    ['Market outlook', report.market_outlook.rationale.evidence_ids],
  ] as const
  return <dialog className="evidence-dialog" ref={dialog} onCancel={(event) => { event.preventDefault(); close() }}
    aria-labelledby="evidence-title" onClick={(event) => { if (event.target === event.currentTarget) close() }}>
    <div className="evidence-content">
      <div className="header-row"><span className="icon-box"><Link2 size={21} aria-hidden="true" /></span>
        <button ref={closeButton} className="icon-button" type="button" onClick={close} aria-label="Close evidence"><X size={21} /></button></div>
      <h2 id="evidence-title">Evidence {source.label}</h2>
      <Badge tone={source.analysis_eligible ? 'teal' : 'neutral'}>{source.analysis_eligible ? 'Analysis eligible' : 'Outside analysis scope'}</Badge>
      <dl className="data-list"><div><dt>Provider</dt><dd>{source.provider ?? 'Unavailable'}</dd></div>
        <div><dt>Source identifier</dt><dd>{source.source_id ?? 'Unavailable'}</dd></div>
        <div><dt>Retrieved</dt><dd>{timestamp(source.retrieved_at)}</dd></div>
      </dl>
      {href ? <a className="button secondary" href={href} target="_blank" rel="noopener noreferrer" title={href}>Open original source <ArrowRight size={16} /></a>
        : <p className="muted-copy">No permitted source link is available.</p>}
      <h3>Supported excerpts</h3>
      {!supported.length && !context.length && <p className="muted-copy">No excerpt was retained for this source.</p>}
      {supported.map((row, index) => <div className="excerpt" key={index}><strong>{row.phrase}</strong><blockquote>{row.excerpt}</blockquote></div>)}
      {context.map((row, index) => <div className="excerpt" key={index}><strong>{human(row.category)}</strong><blockquote>{row.support}</blockquote></div>)}
      <h3>Cited in</h3><div className="pills">{sections.filter(([, ids]) => ids.includes(source.evidence_id)).map(([label]) =>
        <Badge key={label}>{label}</Badge>)}</div>
    </div>
  </dialog>
}

function Frequency({ title, values, display }: { title: string; values: Distribution; display?: Record<string, string> }) {
  const entries = Object.entries(values)
  return <Card><h3>{title}</h3>{entries.length ? <DataTable title={title} headers={['Observation', 'Eligible postings']}
    rows={entries.map(([key, count]) => [display?.[key] ?? key, number(count)])} /> :
    <p className="muted-copy">No observations available.</p>}</Card>
}

function FrequencyChart({ rows, title, denominator }: { rows: { name: string; count: number }[]; title: string; denominator: number }) {
  if (!rows.length) return null
  return <Card className="chart-card"><h3>{title}</h3><p className="muted-copy">{number(denominator)} postings in the denominator.</p>
    <div className="chart-plot" aria-hidden="true" style={{ height: Math.max(160, 34 * rows.length + 34) }}>
      <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 450, height: Math.max(160, 34 * rows.length + 34) }}>
        <BarChart layout="vertical" data={rows} margin={{ top: 8, left: 0, right: 17, bottom: 4 }}>
          <CartesianGrid horizontal={false} stroke="#dfe8e7" />
          <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11, fill: '#536873' }} />
          <YAxis type="category" dataKey="name" width={114} tickFormatter={(value: string) => value.length > 18 ? value.slice(0, 16) + '…' : value}
            tick={{ fontSize: 11, fill: '#415660' }} />
          <Tooltip formatter={(value) => [number(Number(value)), 'Postings']} />
          <Bar dataKey="count" fill="#198479" radius={[0, 5, 5, 0]} barSize={15} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
    <details className="disclosure"><summary>Chart data</summary><DataTable title={title} headers={['Observation', 'Postings']}
      rows={rows.map((row) => [row.name, number(row.count)])} /></details>
  </Card>
}

function SalaryRange({ item, evidence }: { item: SalaryObservation; evidence: ReactNode }) {
  const annual = item.annual_minimum !== null && item.annual_maximum !== null
  const min = annual ? item.annual_minimum! : item.minimum
  const max = annual ? item.annual_maximum! : item.maximum
  const midpoint = item.annual_midpoint
  return <div className="salary-range" aria-label="Individual salary observation">
    <div className="header-row"><h3>Individual salary observation</h3>{evidence}</div>
    <p className="muted-copy">{item.currency} · {annual ? 'Annualized' : 'Per ' + item.period} · {human(item.kind)} salary kind</p>
    <div className="salary-line" aria-hidden="true"><span /><span /><span /></div>
    <div className="salary-labels"><strong>{money(min, item.currency)}</strong><strong>{money(max, item.currency)}</strong></div>
    {midpoint !== null && <p className="midpoint">Observation midpoint <strong>{money(midpoint, item.currency)}</strong></p>}
  </div>
}

function GroupTable({ groups }: { groups: SalaryGroup[] }) {
  return <DataTable title="Comparable compensation groups" headers={['Currency and kind', 'Sample', 'Annual median', 'P25', 'P75', 'Middle 50%', 'Confidence']}
    rows={groups.map((group) => [
      group.currency + ' · ' + human(group.kind) + (group.seniority ? ' · ' + human(group.seniority) : ''),
      number(group.count), money(group.median, group.currency), money(group.p25, group.currency), money(group.p75, group.currency),
      group.middle_50_band ? group.middle_50_band.map((value) => money(value, group.currency)).join(' – ') : 'Unavailable',
      <ConfidenceBadge key="confidence" level={group.confidence.level} />,
    ])} />
}

export function Report({ report, run, download }: { report: MarketBrief; run: Run; download: (type: 'json' | 'md') => void }) {
  const [tab, setTab] = useState<Tab>('Overview')
  const [selected, setSelected] = useState<Reference | null>(null)
  const lookup = new Map(report.evidence_references.map((source) => [source.evidence_id, source]))
  const links = (ids: string[]) => <Links ids={ids} lookup={lookup} open={setSelected} />
  const plan = report.search_plan
  const d = report.demand.metrics
  const salary = report.compensation.metrics
  const outlook = report.market_outlook
  const skill = report.skills
  const recommendations = report.recommendations
  const notes = report.run_notes
  const source = notes.source
  const tiedEmployers = Object.values(d.employer_frequency).length > 0 &&
    new Set(Object.values(d.employer_frequency)).size === 1
  const kpis = [
    { name: 'Relevant postings', value: number(d.relevant_unique_count), icon: ScanSearch, hint: `Target ${number(d.target)}` },
    { name: 'Distinct employers', value: number(d.distinct_employers), icon: Landmark, hint: 'Observed in sample' },
    { name: 'Analyzed postings', value: number(d.successfully_analyzed_count), icon: ListChecks, hint: `${number(d.analysis_eligible_count)} eligible` },
    { name: 'Salary disclosure', value: percent(salary.disclosure_coverage), icon: BarChart3, hint: `${number(salary.salary_text_count)} of ${number(salary.eligible_count)} eligible` },
    { name: 'Market outlook', value: human(outlook.classification), icon: Target, hint: outlook.rationale.level + ' confidence' },
  ]
  function finding(row: Insight) {
    return <div className="finding"><p>{row.text}</p><div className="finding-meta">
      <ConfidenceBadge level={row.level} /><span>{number(row.evidence_count)} of {number(row.denominator)} evidence records</span>
    </div>{links(row.evidence_ids)}</div>
  }
  function recommendationGroup(title: string, items: typeof recommendations.potential_core) {
    return <Card key={title}><h3>{title}</h3>{items.length
      ? items.map((item, index) => <div className="recommendation" key={index}><strong>{item.action}</strong>{finding(item.rationale)}</div>)
      : <p className="muted-copy">No supported items for this group.</p>}</Card>
  }
  return <>
    <section className="report-head">
      <div className="header-row"><div className="pills">
        <Badge tone={report.data_origin === 'synthetic' ? 'teal' : 'neutral'}>{report.data_origin === 'synthetic'
          ? <><FlaskConical size={14} aria-hidden="true" /> Synthetic demo</> : 'Private market evidence'}</Badge>
        {run.mode === 'imported' && <Badge>Imported brief</Badge>}
        <Badge tone={report.status === 'complete' ? 'teal' : 'amber'}>{human(report.status)}</Badge>
      </div><div className="row-actions">
        <button type="button" className="button secondary" onClick={() => download('json')}><ArrowDownToLine size={16} /> JSON</button>
        <button type="button" className="button primary" onClick={() => download('md')}><ArrowDownToLine size={16} /> Markdown</button>
      </div></div>
      <h1>{plan.canonical_title}</h1>
      <div className="report-meta"><span><MapPin size={16} aria-hidden="true" />{plan.location}, {countries[plan.country] ?? plan.country}</span>
        <span><CalendarDays size={16} aria-hidden="true" />{day(plan.start_date)} – {day(plan.end_date)}</span>
        <span><FileText size={16} aria-hidden="true" />Generated {timestamp(report.generated_at)}</span>
        <ConfidenceBadge level={d.confidence.level} /></div>
    </section>
    <nav className="brief-tabs" aria-label="Brief sections">{tabs.map((item) => <button key={item}
      type="button" aria-pressed={tab === item} onClick={() => setTab(item)}>{item}</button>)}</nav>
    {tab === 'Overview' && <div className="stack">
      <div className="kpi-grid">{kpis.map(({ name, value, icon: Icon, hint }) => <Card key={name} className="kpi">
        <div><span>{name}</span><Icon size={17} aria-hidden="true" /></div><strong>{value}</strong><small>{hint}</small>
      </Card>)}</div>
      <div className="overview-grid"><Card><h2>Executive summary</h2>{report.executive_summary.map((row, index) =>
        <div key={index}>{finding(row)}</div>)}</Card>
      <Card className="outlook"><span className="icon-box"><Target size={21} aria-hidden="true" /></span><h2>Market outlook</h2>
        <Badge tone={outlook.classification === 'insufficient_evidence' ? 'amber' : 'teal'}>{human(outlook.classification)}</Badge>
        {finding(outlook.rationale)}
        <h3>Indicators considered</h3><ul className="body-list">{outlook.indicators_considered.map((item) => <li key={item}>{item}</li>)}</ul>
        {outlook.missing_indicators.length > 0 && <><h3>Missing indicators</h3><ul className="body-list">
          {outlook.missing_indicators.map((item) => <li key={item}>{item}</li>)}</ul></>}
      </Card></div>
      {report.limitations.length > 0 && <Card><h2>Evidence limitations</h2><ul className="body-list">
        {report.limitations.map((item, index) => <li key={index}>{item}</li>)}</ul></Card>}
    </div>}

    {tab === 'Hiring demand' && <div className="stack">
      <Card><h2>Hiring demand</h2>{finding(report.demand.insight)}
        <DataTable title="Search coverage" headers={['Measure', 'Count']} rows={[
          ['Relevant unique postings', number(d.relevant_unique_count)], ['Search target', number(d.target)],
          [d.target_attainment_actual == null ? 'Target attainment (capped at 100%)' : 'Actual target attainment',
            percent(d.target_attainment_actual ?? d.target_attainment)],
          ['Analysis eligible', number(d.analysis_eligible_count)], ['Analyzed', number(d.successfully_analyzed_count)],
          ['Distinct employers', number(d.distinct_employers)],
        ]} />
      </Card>
      <Card><h3>Publication and update coverage</h3>
        {d.recency.publication_unknown > 0 && d.recency.publication_coverage === 0 &&
          <p>Original publication dates are unavailable for the observed sample.</p>}
        <DataTable title="Publication and update timestamps" headers={['Timestamp', 'In window', 'Outside', 'Unknown', 'Coverage']} rows={[
          ['Original publication', number(d.recency.publication_in_window), number(d.recency.publication_outside_window),
            number(d.recency.publication_unknown), percent(d.recency.publication_coverage)],
          ['Last update', number(d.recency.update_in_window), number(d.recency.update_outside_window),
            number(d.recency.update_unknown), percent(d.recency.update_coverage)],
        ]} />
      </Card>
      <div className="two-grid">
        {tiedEmployers ? <Card><h3>Observed employers</h3><p>Employers are tied on posting volume in this sample.</p>
          <div className="pills">{Object.keys(d.employer_frequency).sort().map((key) =>
            <Badge key={key}>{d.employer_display_names?.[key] ?? key}</Badge>)}</div></Card> :
          <Frequency title="Employer frequency" values={d.employer_frequency} display={d.employer_display_names} />}
        <Frequency title="Observed job titles" values={d.title_frequency} display={d.title_display_names} />
        <Frequency title="Geography" values={d.geographic_frequency} />
        <Frequency title="Seniority" values={d.seniority_frequency} />
        <Frequency title="Employment type" values={d.employment_type_frequency} />
        <Frequency title="Work arrangement" values={d.work_arrangement_frequency} />
      </div>
    </div>}

    {tab === 'Compensation' && <div className="stack">
      <Card><h2>Compensation</h2>{finding(report.compensation.insight)}
        <div className="comp-meta"><div><span>Salary disclosure</span><strong>{percent(salary.disclosure_coverage)}</strong>
          <small>{number(salary.salary_text_count)} of {number(salary.eligible_count)} eligible postings</small></div>
        <div><span>Usable annual compensation</span><strong>{number(salary.usable_annual_count)}</strong>
          <small>{percent(salary.usable_coverage)} of eligible postings</small></div>
        <div><span>Recommended annual band</span><strong>{recommendations.salary_band
          ? money(recommendations.salary_band.annual_lower, recommendations.salary_band.currency) + ' – ' +
            money(recommendations.salary_band.annual_upper, recommendations.salary_band.currency) : 'Unavailable'}</strong></div></div>
      </Card>
      {salary.observations.length === 1 && <Card><SalaryRange item={salary.observations[0]} evidence={links([salary.observations[0].evidence_id])} /></Card>}
      {salary.observations.length > 1 && <Card><h3>Individual observations</h3>
        <DataTable title="Individual salary observations" headers={['Currency and kind', 'Source pay', 'Period', 'Annual midpoint', 'Evidence']}
          rows={salary.observations.map((item) => [item.currency + ' · ' + human(item.kind),
            money(item.minimum, item.currency) + ' – ' + money(item.maximum, item.currency), human(item.period),
            money(item.annual_midpoint, item.currency), links([item.evidence_id])])} /></Card>}
      <Card><h3>Comparable salary groups</h3>
        {salary.groups.length ? <GroupTable groups={[...salary.groups, ...salary.seniority_groups]} /> :
          <p className="muted-copy">No comparable annual compensation is available in this sample.</p>}
        {salary.usable_annual_count === 1 && <p>Market median and percentile bands are unavailable with one usable observation.</p>}
        <p className="muted-copy">{report.compensation.annualization_method}</p>
      </Card>
    </div>}

    {tab === 'Skills' && <div className="stack">
      <Card><h2>Skills and competencies</h2>{finding(skill.insight)}
        {skill.ranked.some((row) => row.tied) && <p>Equal posting counts share a rank. Alphabetical order within a tie does not indicate higher demand.</p>}
      </Card>
      {skill.ranked.length === 0 && <Card><h3>Ranked skills unavailable</h3><p>No supported skill mentions were retained.</p></Card>}
      <FrequencyChart title="Observed skill mentions" rows={skill.ranked.slice(0, 8).map((row) =>
        ({ name: row.frequency.name, count: row.frequency.count }))} denominator={skill.analyzed_count} />
      {[
        ['Technical skills', 'technical'], ['Named tools', 'tool'], ['Soft skills', 'soft'], ['Domain expertise', 'domain'],
      ].map(([title, category]) => {
        const rows = skill.ranked.filter((row) => row.frequency.category === category)
        return rows.length > 0 && <Card key={category}><h3>{title}</h3>
          <DataTable title={title} headers={['Rank and skill', 'Postings', 'Analyzed share', 'Required', 'Preferred', 'Confidence', 'Evidence']}
            rows={rows.map((row) => [
              <span key="name"><span className="rank">#{row.rank}{row.tied ? ' tie' : ''}</span> {row.frequency.name}</span>,
              number(row.frequency.count), percent(row.frequency.share), number(row.required_postings),
              number(row.preferred_postings), <ConfidenceBadge key="confidence" level={row.frequency.confidence.level} />,
              links(row.frequency.confidence.evidence_ids),
            ])} /></Card>
      })}
      {skill.contextual_evidence.length > 0 && <Card><h3>Responsibilities and business context</h3>
        <DataTable title="Responsibilities and business context" headers={['Source phrase', 'Category', 'Evidence']}
          rows={skill.contextual_evidence.map((row) => [row.phrase, human(row.category), links([row.evidence_id])])} /></Card>}
    </div>}

    {tab === 'Recommendations' && <div className="stack">
      <Card><h2>Hiring recommendations</h2><p>Up to four items are shown per skill group. Equal counts follow alphabetical order.</p></Card>
      <div className="two-grid">{recommendationGroup('Recommended job title', [recommendations.title])}
        {recommendationGroup('Salary recommendation', [recommendations.salary])}</div>
      {recommendationGroup('Potential core requirements', recommendations.potential_core)}
      {recommendationGroup('Optional competencies', recommendations.optional)}
      {recommendationGroup('Confirm with the hiring manager', recommendations.confirm_with_hiring_manager)}
      {recommendationGroup('Hiring strategy', recommendations.strategy)}
    </div>}

    {tab === 'Run notes' && <div className="stack">
      <Card><h2>Run notes</h2>{run.mode === 'imported' && <p>This session loaded a saved brief. It made no provider or model requests.
        The figures below reflect the original run when available.</p>}
        {report.data_origin === 'synthetic' && <p>Counts for this fictional workflow are local fixture invocations. Groq and Jooble usage is zero.</p>}
        <details className="disclosure" open><summary>Interpreted scope and assumptions</summary>
          <p>{source.original_request ?? report.original_hiring_request ?? 'Original request unavailable in this export.'}</p><PlanDetails plan={plan} />
        </details>
        <details className="disclosure"><summary>Clarification history</summary>
          <p>Attempts: {source.clarification_attempts ?? 'Unavailable'}</p>
          {source.clarification_history?.map((turn, i) => <DataTable key={i} title={`Clarification ${i + 1}`}
            headers={['Question', 'Answer']} rows={turn.questions.map((q, index) => [q, turn.answers[index] || 'Unanswered'])} />)}
        </details>
        <details className="disclosure"><summary>Search attempts and broadening</summary>
          {source.search_attempts ? source.search_attempts.map((attempt) => <div key={attempt.attempt} className="recommendation">
            <strong>Attempt {attempt.attempt}</strong><p>{attempt.reason}</p><p>{attempt.queries.join(' · ')}</p>
            <p>{attempt.pages.length} pages · {attempt.remaining_budget} requests remaining</p>
            {attempt.pages.length > 0 && <DataTable title={`Executed searches for attempt ${attempt.attempt}`}
              headers={['Executed query', 'Page', 'Provider total', 'Retrieved', 'Normalized', 'Outcome']}
              rows={attempt.pages.map((page) => [page.keywords, number(page.page),
                page.provider_total == null ? 'Unavailable' : number(page.provider_total), number(page.raw_count),
                number(page.normalized_count), human(page.outcome)])} />}</div>) :
            <p>Search history unavailable in this export.</p>}
        </details>
        <details className="disclosure"><summary>Request counts and coverage</summary>
          <DataTable title="Run diagnostics" headers={['Measure', 'Value']} rows={[
            [report.data_origin === 'synthetic' ? 'Fixture provider invocations' : 'Provider requests', source.provider_requests ?? 'Unavailable'],
            ['Tool rounds', source.tool_rounds ?? 'Unavailable'],
            [report.data_origin === 'synthetic' ? 'Fixture planning invocations' : 'Planning model requests', source.planning_llm_calls ?? 'Unavailable'],
            [report.data_origin === 'synthetic' ? 'Fixture analysis invocations' : 'Analysis model requests', notes.analysis.llm_calls],
            [report.data_origin === 'synthetic' ? 'Fixture narrative invocations' : 'Report model requests', notes.report_llm_calls],
            ['Successful batches', notes.analysis.successful_batches],
            ['Failed batches', notes.analysis.failed_batches], ['Skipped batches', notes.analysis.skipped_batches],
            ...Object.entries(source.discovery_counts ?? {}).map(([key, value]) => [human(key), value]),
            ['Completion reason', human(source.completion_reason)], ['Provider errors', source.provider_error_count ?? 'Unavailable'],
          ]} />
        </details>
        {(source.rejection_reasons != null || source.uncertainty_reasons != null) && <details className="disclosure">
          <summary>Eligibility reasons</summary>
          <p>A posting can have more than one reason for its outcome.</p>
          {([['Rejected', source.rejection_reasons], ['Uncertain', source.uncertainty_reasons]] as const).map(([label, reasons]) =>
            reasons == null ? <p key={label}>{label} reasons are unavailable.</p> : Object.keys(reasons).length > 0
              ? <DataTable key={label} title={`${label} eligibility reasons`} headers={['Reason', 'Postings']}
                rows={Object.entries(reasons).map(([reason, count]) => [human(reason), number(count)])} />
              : <p key={label}>No {label.toLowerCase()} postings recorded.</p>)}
        </details>}
      </Card>
      <Card><h3>Evidence appendix</h3>{report.evidence_references.length
        ? links(report.evidence_references.map((row) => row.evidence_id)) : <p>No accepted source references.</p>}</Card>
      {report.warnings.length > 0 && <Card><h3>Warnings</h3><ul className="body-list">{report.warnings.map((warning, index) =>
        <li key={index}>{warning}</li>)}</ul></Card>}
    </div>}
    {selected && <EvidenceDialog source={selected} report={report} close={() => setSelected(null)} />}
  </>
}
