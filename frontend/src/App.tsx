import { ArrowRight, BookOpen, ChartNoAxesCombined, ChevronRight, CloudOff, FileText, FlaskConical,
  Menu, Plus, Radar, ShieldCheck, Upload, X } from 'lucide-react'
import { useState } from 'react'
import type { ChangeEvent } from 'react'
import { Report } from './Report'
import { Research } from './Research'
import { RunPage } from './RunPage'
import type { Example, StartRequest } from './types'
import { Badge, Card, Empty, NextAction, Notice, PageTitle, Spinner } from './ui'
import { useWorkspace } from './useWorkspace'

const navigation = [
  { id: 'research', name: 'New research', icon: Plus },
  { id: 'current', name: 'Current research', icon: Radar },
  { id: 'brief', name: 'Market brief', icon: FileText },
  { id: 'examples', name: 'Examples', icon: FlaskConical },
  { id: 'methodology', name: 'Methodology', icon: BookOpen },
] as const
type Page = typeof navigation[number]['id']

export default function App() {
  const workspace = useWorkspace()
  const [page, setPage] = useState<Page>(() => workspace.runId ? 'current' : 'research')
  const [menu, setMenu] = useState(false)
  function navigate(next: Page) {
    setPage(next)
    setMenu(false)
    window.scrollTo(0, 0)
  }
  async function start(body: StartRequest) {
    const started = await workspace.start(body)
    if (started) navigate('current')
    return started
  }
  function example(item: Example) {
    void start({ request: item.request, mode: 'demo', example_id: item.id })
  }
  async function upload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (file && await workspace.upload(file)) navigate('brief')
  }
  const canImport = workspace.capabilities?.report_import_enabled === true
  const uploadButton = canImport && <label className="button secondary upload-button">
    <Upload size={16} aria-hidden="true" /> Import a saved brief
    <input type="file" aria-label="Import a saved brief" accept=".json,application/json"
      disabled={workspace.pending} onChange={(event) => void upload(event)} />
  </label>
  return <div className="app-shell">
    <a href="#main-content" className="skip-link">Skip to content</a>
    {menu && <button type="button" className="menu-backdrop" aria-label="Close navigation" onClick={() => setMenu(false)} />}
    <aside className={`sidebar ${menu ? 'menu-open' : ''}`}>
      <button type="button" className="brand" onClick={() => navigate('research')}>
        <span className="brand-icon"><ChartNoAxesCombined size={23} aria-hidden="true" /></span>
        <span><strong>Talent Market Scout</strong><small>AI-powered hiring intelligence</small></span>
      </button>
      <nav aria-label="Main navigation">
        {navigation.map(({ id, name, icon: Icon }) => <button type="button" key={id}
          className={`nav-item ${page === id ? 'nav-active' : ''}`} aria-current={page === id ? 'page' : undefined}
          onClick={() => navigate(id)}>
          <Icon size={19} aria-hidden="true" /><span>{name}</span>
          {page === id && <ChevronRight size={15} className="nav-arrow" aria-hidden="true" />}
        </button>)}
      </nav>
      <div className="sidebar-footer"><ShieldCheck size={18} aria-hidden="true" /><div>
        <strong>Local workspace</strong><small>Session-scoped research</small>
      </div></div>
    </aside>
    <div className="workspace">
      <header className="topbar">
        <div className="breadcrumbs">
          <button type="button" className="icon-button mobile-toggle" aria-expanded={menu}
            aria-label={menu ? 'Close navigation' : 'Open navigation'} onClick={() => setMenu(!menu)}>
            {menu ? <X size={22} /> : <Menu size={22} />}
          </button>
          <span className="crumb-root">Research workspace</span><ChevronRight size={15} className="crumb-chevron" aria-hidden="true" />
          <strong>{navigation.find((item) => item.id === page)?.name}</strong>
        </div>
        <div className="topbar-actions">
          <Badge tone={workspace.capabilities?.live_enabled ? 'teal' : 'neutral'}><span className="status-dot" />
            {workspace.capabilities?.live_enabled ? 'Local live access' : 'Synthetic available'}
          </Badge>
        </div>
      </header>
      <main id="main-content" className="content" tabIndex={-1}>
        {workspace.error && <Notice title="Unable to complete the request"
          action={<div className="error-actions"><button type="button" className="button secondary compact-button"
            onClick={workspace.retry}>Retry connection</button><button type="button" className="icon-button"
            aria-label="Dismiss error" onClick={workspace.dismissError}><X size={17} /></button></div>}>{workspace.error}</Notice>}
        {page === 'research' && <Research capabilities={workspace.capabilities} examples={workspace.examples}
          pending={workspace.pending} start={start} openExamples={() => navigate('examples')} />}
        {page === 'current' && <RunPage run={workspace.run} pending={workspace.pending} loading={!!workspace.runId}
          resume={workspace.resume} cancel={workspace.cancel} openReport={() => navigate('brief')} startNew={() => navigate('research')} />}
        {page === 'brief' && (workspace.report && workspace.run ? <Report key={workspace.report.report_id}
          report={workspace.report} run={workspace.run} download={(type) => void workspace.download(type)} /> : <>
          <PageTitle title="Market brief">Review demand, compensation, and recommendations backed by the observed sample.</PageTitle>
          {workspace.run?.report_available ? <Card><Spinner label="Loading validated brief…" /></Card> :
            <Empty title="No brief is open" description={canImport
              ? 'Complete a research run or open a validated MarketBrief JSON export.' : 'Complete a synthetic research run to open its brief.'}
              action={<div className="row-actions">{uploadButton}
                <NextAction onClick={() => navigate(workspace.run ? 'current' : 'research')}>{workspace.run ? 'View research' : 'New research'}</NextAction>
              </div>} />}
        </>)}
        {page === 'examples' && <>
          <PageTitle title="Synthetic examples">Try the workflow with fictional evidence and no external API usage.</PageTitle>
          <div className="examples-grid">
            {workspace.examples.map((item) => <Card key={item.id} className="example-card">
              <div className="header-row"><span className="icon-box"><FlaskConical size={21} aria-hidden="true" /></span><Badge tone="teal">Synthetic</Badge></div>
              <h2>{item.title}</h2><p>{item.description}</p>
              <button type="button" className="text-button" onClick={() => example(item)} disabled={workspace.pending}>
                Run example <ArrowRight size={15} aria-hidden="true" /></button>
            </Card>)}
          </div>
          {!workspace.examples.length && workspace.connecting && <Card><Spinner label="Loading examples…" /></Card>}
          {canImport && <Card className="import-card"><span className="icon-box muted"><Upload size={20} aria-hidden="true" /></span>
            <div><h2>Have an existing brief?</h2><p>Open a private JSON export locally without repeating research.</p></div>{uploadButton}</Card>}
        </>}
        {page === 'methodology' && <>
          <PageTitle title="Methodology">What Scout measures, how evidence is used, and where the sample has limits.</PageTitle>
          <div className="two-grid">
            <Card><h2>Demand measures observed listings</h2><p>The brief reports the unique relevant postings retrieved within the
              approved scope. Provider totals and search targets describe the search, and do not establish total market demand.</p></Card>
            <Card><h2>Compensation stays comparable</h2><p>Annualized figures are grouped by currency, salary kind and, when available,
              seniority. A single disclosure is an individual observation. A market median or recommended band needs enough comparable observations.</p></Card>
            <Card><h2>Skills cite their evidence</h2><p>Observed skills are counted once per analyzed posting. A mention, a preference
              and a requirement are separate. Open an evidence label to inspect its available source details.</p></Card>
            <Card><h2>Outlook can remain unavailable</h2><p>Hiring funnel measures are needed to classify hiring conditions. Postings alone
              do not measure candidate supply or time to fill.</p></Card>
            <Card><h2>Publication and update dates differ</h2><p>Update timestamps record when a listing changed. Publication coverage can
              remain unavailable even when update timestamps are present.</p></Card>
            <Card><h2>Research stays in the local session</h2><p>Server restarts and session expiration remove in-memory runs. Save private
              downloads when you need them later. Synthetic examples are fictional and use no external providers.</p></Card>
          </div>
        </>}
      </main>
      <footer className="workspace-footer"><CloudOff size={15} aria-hidden="true" /> Local research workspace</footer>
    </div>
  </div>
}
