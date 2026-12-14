export type Status = 'running' | 'discovering' | 'analyzing' | 'generating_report' | 'awaiting_clarification' |
  'cancelling' | 'cancelled' | 'failed' | 'completed' | 'completed_with_limitations'
export type Mode = 'demo' | 'live' | 'imported'
export type Distribution = Record<string, number>

export interface Plan {
  canonical_title: string
  title_variants: string[]
  country: string
  location: string
  start_date: string
  end_date: string
  target_postings: number
  seniority: string | null
  work_arrangement: string | null
  employment_type?: string | null
  preferred_currency: string | null
  assumptions: string[]
}

export interface Example {
  id: string
  title: string
  request: string
  description: string
  workflow: 'complete' | 'clarification' | 'empty'
  synthetic: true
}

export interface Capabilities {
  demo_enabled: true
  report_import_enabled: boolean
  live_enabled: boolean
  live_markets: string[]
  session_ttl_minutes: number
  limits: { target_postings: number; max_provider_calls: number; max_analysis_calls: number }
}

export interface StartRequest {
  request: string
  mode: 'demo' | 'live'
  example_id?: string
  target_postings?: number
  max_provider_calls?: number
  max_analysis_calls?: number
}

export interface Clarification {
  revision: string
  questions: string[]
  choices: Record<string, string[]>
  attempt: number
}

export interface ProgressEvent {
  sequence: number
  stage: string
  label: string
  state: 'started' | 'finished' | 'waiting' | 'notice'
}

export interface Run {
  id: string
  mode: Mode
  request: string | null
  status: Status
  updated_at: string
  stage: string | null
  criteria: { role: string | null; location: string | null; country: string | null } | null
  plan: Plan | null
  clarification: Clarification | null
  counts: Record<'provider_requests' | 'raw_postings' | 'unique_postings' | 'relevant_postings' |
    'rejected_postings' | 'current_batch' | 'total_batches' | 'analyzed_postings', number | null>
  attempts: { attempt: number; pages: number; reason: string }[]
  events: ProgressEvent[]
  report_available: boolean
  warnings: string[]
  error: { code: string; message: string } | null
}

export interface Confidence {
  level: 'High' | 'Medium' | 'Low'
  evidence_ids: string[]
  evidence_count: number
  denominator: number
  limitations: string[]
}
export interface Insight extends Confidence { text: string }

export interface Reference {
  label: string
  evidence_id: string
  provider: string | null
  source_id: string | null
  source_url: string | null
  retrieved_at: string | null
  analysis_eligible: boolean
}

export interface Demand {
  relevant_unique_count: number
  analysis_eligible_count: number
  successfully_analyzed_count: number
  distinct_employers: number
  employer_frequency: Distribution
  employer_display_names?: Record<string, string>
  title_frequency: Distribution
  title_display_names?: Record<string, string>
  geographic_frequency: Distribution
  seniority_frequency: Distribution
  employment_type_frequency: Distribution
  work_arrangement_frequency: Distribution
  target: number
  target_attainment: number
  target_attainment_actual?: number | null
  recency: {
    publication_in_window: number; publication_outside_window: number; publication_unknown: number
    update_in_window: number; update_outside_window: number; update_unknown: number
    publication_coverage: number | null; update_coverage: number | null
  }
  confidence: Confidence
}

export interface SalaryObservation {
  evidence_id: string
  currency: string
  period: string
  minimum: number
  maximum: number
  annual_minimum: number | null
  annual_maximum: number | null
  annual_midpoint: number | null
  kind: string
}

export interface SalaryGroup {
  currency: string
  kind: string
  seniority: string | null
  count: number
  minimum: number
  maximum: number
  median: number | null
  p25: number | null
  p75: number | null
  middle_50_band: [number, number] | null
  confidence: Confidence
}

export interface Compensation {
  eligible_count: number
  salary_text_count: number
  usable_annual_count: number
  disclosure_coverage: number | null
  usable_coverage: number | null
  observations: SalaryObservation[]
  groups: SalaryGroup[]
  seniority_groups: SalaryGroup[]
}

export interface SkillEvidence {
  evidence_id: string
  phrase: string
  category: string
  support: string
  requirement: string
}

export interface RankedSkill {
  rank: number
  tied: boolean
  required_postings: number
  preferred_postings: number
  frequency: {
    name: string
    category: 'technical' | 'tool' | 'soft' | 'domain'
    count: number
    share: number | null
    evidence: SkillEvidence[]
    confidence: Confidence
  }
}

export interface Recommendation { action: string; rationale: Insight }

export interface MarketBrief {
  schema_version: '1.0'
  report_id: string
  generated_at: string
  search_plan: Plan
  original_hiring_request: string | null
  status: 'complete' | 'limited_evidence' | 'insufficient_evidence'
  data_origin: 'private' | 'synthetic'
  executive_summary: Insight[]
  demand: { metrics: Demand; insight: Insight }
  compensation: { metrics: Compensation; insight: Insight; annualization_method: string }
  skills: { analyzed_count: number; ranked: RankedSkill[]; contextual_evidence: SkillEvidence[]; insight: Insight }
  recommendations: {
    title: Recommendation; salary: Recommendation; salary_band: {
      currency: string; annual_lower: number; annual_upper: number
    } | null
    potential_core: Recommendation[]; optional: Recommendation[]; confirm_with_hiring_manager: Recommendation[]
    strategy: Recommendation[]
  }
  market_outlook: {
    classification: 'favourable' | 'competitive' | 'hard_to_fill' | 'insufficient_evidence'
    rationale: Insight
    indicators_considered: string[]
    missing_indicators: string[]
  }
  evidence_references: Reference[]
  run_notes: {
    source: {
      original_request: string | null
      clarification_history: { questions: string[]; answers: string[] }[] | null
      clarification_attempts: number | null
      discovery_counts: Distribution | null
      rejection_reasons?: Distribution | null
      uncertainty_reasons?: Distribution | null
      search_attempts: { attempt: number; reason: string; queries: string[]; remaining_budget: number;
        pages: { page: number; keywords: string; provider_total: number | null; raw_count: number;
          normalized_count: number; outcome: string }[] }[] | null
      provider_requests: number | null
      tool_rounds: number | null
      planning_llm_calls: number | null
      provider_error_count: number | null
      completion_reason: string | null
    }
    assumptions: string[]
    analysis: { eligible_count: number; analyzed_count: number; successful_batches: number; failed_batches: number;
      skipped_batches: number; llm_calls: number }
    analysis_status: string
    report_llm_calls: number
    report_repair_attempts: number
    narrative: string
    warnings: string[]
    limitations: string[]
  }
  warnings: string[]
  limitations: string[]
}
