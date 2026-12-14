import { AlertCircle, ArrowRight, Check, Circle, FileSearch, LoaderCircle } from 'lucide-react'
import type { ReactNode } from 'react'
import type { Status } from './types'

export const number = (value: number | null | undefined) =>
  value === null || value === undefined ? '—' : new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 }).format(value)

export const percent = (value: number | null | undefined) =>
  value === null || value === undefined ? 'Unavailable' : number(value) + '%'

export const money = (value: number | null | undefined, currency: string) =>
  value === null || value === undefined ? 'Unavailable' : currency + ' ' + number(value)

export const human = (value: string | null | undefined) => {
  if (!value) return 'Unavailable'
  const words = value.replaceAll('_', ' ')
  return words[0].toUpperCase() + words.slice(1)
}

export const day = (value: string | null | undefined) => {
  if (!value) return 'Unavailable'
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime()) ? 'Unavailable' : new Intl.DateTimeFormat('en-GB', {
    day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC',
  }).format(parsed)
}

export const timestamp = (value: string | null | undefined) => {
  if (!value) return 'Unavailable'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.valueOf())) return 'Unavailable'
  return new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeStyle: 'medium', timeZone: 'UTC' }).format(parsed) + ' UTC'
}

export const countries: Record<string, string> = { IN: 'India', US: 'United States' }

export const statusLabel: Record<Status, string> = {
  running: 'In progress', discovering: 'Searching listings', analyzing: 'Analyzing evidence',
  generating_report: 'Preparing brief', awaiting_clarification: 'Needs clarification',
  cancelling: 'Cancelling', cancelled: 'Cancelled', failed: 'Research failed',
  completed: 'Brief ready', completed_with_limitations: 'Brief ready · limited evidence',
}

export function Badge({ children, tone = 'neutral' }: {
  children: ReactNode; tone?: 'neutral' | 'teal' | 'amber' | 'red'
}) {
  return <span className={`badge badge-${tone}`}>{children}</span>
}

export function ConfidenceBadge({ level }: { level: 'Low' | 'Medium' | 'High' }) {
  return <Badge tone={level === 'Low' ? 'amber' : 'teal'}><Circle size={7} fill="currentColor" aria-hidden="true" />{level} confidence</Badge>
}

export function PageTitle({ title, children }: { title: string; children?: ReactNode }) {
  return <header className="page-title"><h1>{title}</h1>{children && <p>{children}</p>}</header>
}

export function Card({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <section className={`card ${className}`}>{children}</section>
}

export function Notice({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return <div className="notice" role="alert"><AlertCircle size={19} aria-hidden="true" /><div>
    <strong>{title}</strong>{children && <p>{children}</p>}
  </div>{action}</div>
}

export function Empty({ title, description, action }: { title: string; description: string; action?: ReactNode }) {
  return <Card className="empty"><span className="empty-icon"><FileSearch size={25} aria-hidden="true" /></span>
    <h2>{title}</h2><p>{description}</p>{action}</Card>
}

export function Spinner({ label }: { label: string }) {
  return <span className="spinner-line" role="status"><LoaderCircle size={17} className="slow-spin" aria-hidden="true" />{label}</span>
}

export function NextAction({ children, onClick, disabled }: {
  children: ReactNode; onClick: () => void; disabled?: boolean
}) {
  return <button className="button primary" type="button" disabled={disabled} onClick={onClick}>
    {children}<ArrowRight size={17} aria-hidden="true" /></button>
}

export function DoneIcon() {
  return <span className="timeline-mark done"><Check size={14} aria-hidden="true" /></span>
}
