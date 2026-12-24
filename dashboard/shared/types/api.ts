/** What the backend sends. The Python models in backend/src/draftline/api are the source. */

export type Role = 'reviewer' | 'viewer'
export type DraftStatus = 'pending' | 'approved' | 'rejected'
export type Json = string | number | boolean | null | Json[] | { [key: string]: Json }

export interface Me {
  username: string
  role: Role
}

export interface SourceRef {
  segment_id: string
  quote: string
}

export interface SourceText {
  id: string
  text: string
}

export interface Claim {
  label: string
  text: string
  status: 'good' | 'bad' | 'unsure' | 'neutral'
  sources: SourceRef[]
}

export interface DraftView {
  title: string
  summary: string
  outcome: string | null
  warnings: Claim[]
  notes: string[]
  facts: { label: string, value: string }[]
  missing: string[]
  groups: { title: string, claims: Claim[] }[]
  editable: { label: string, text: string } | null
  link: string | null
  on_approval: string
}

export interface DraftSummary {
  id: string
  workflow: string
  title: string
  outcome: string | null
  warnings: number
  status: DraftStatus
  created_at: string
}

export interface DraftList {
  drafts: DraftSummary[]
  total: number
  workflows: string[]
}

export interface CorrectionField {
  name: string
  label: string
  options: Record<string, string>
  multiple: boolean
}

export type Correction = Record<string, string[]>

export interface NewCase {
  case_id: string
  yaml: string
  split: 'dev' | 'holdout'
  files: string[]
  outcome: 'fails' | 'passes' | 'needs_live_run' | 'not_saved'
  failed_checks: string[]
  possible_names: string[]
}

export interface DraftDetail {
  id: string
  run_id: string
  workflow: string
  workflow_version: string
  view: DraftView
  sources: SourceText[]
  status: DraftStatus
  decided_by: string | null
  decided_at: string | null
  reason: string | null
  edited_text: string | null
  created_at: string
  execution: {
    status: 'started' | 'succeeded' | 'failed'
    result: { summary: string, reference: string | null } | null
    error: string | null
  } | null
  follow_ups: { state: string, seen_at: string }[]
  correction_fields: CorrectionField[]
  eval_case: NewCase | null
}

export interface Rate {
  passed: number
  total: number
}

export interface EvalRun {
  name: string
  workflow: string
  workflow_version: string
  model: string
  prompts: string[]
  commit: string
  created_at: string
  cost_usd: string
  cases: Rate
  categories: Record<string, Rate>
}

export interface EvalDetail {
  run: EvalRun
  failed: {
    id: string
    category: string
    error: string | null
    scores: { check: string, passed: boolean, expected: Json, actual: Json }[]
  }[]
}

export interface Run {
  id: string
  workflow: string
  workflow_version: string
  mode: 'mock' | 'live'
  as_of: string
  status: 'running' | 'succeeded' | 'failed'
  error: string | null
  cost_usd: string
  started_at: string
  seconds: number | null
  steps: number
}

export interface RunList {
  runs: Run[]
  total: number
}

export interface RunDetail {
  run: Run
  draft_id: string | null
  steps: {
    name: string
    status: string
    model: string
    prompt: string
    prompt_hash: string
    input_refs: string[]
    input_tokens: number
    output_tokens: number
    cost_usd: string
    duration_ms: number
    output: Json
    error: string | null
  }[]
}
