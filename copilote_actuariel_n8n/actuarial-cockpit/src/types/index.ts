// ── Types partagés ──────────────────────────────────────────────────────────

export type AgentName =
  | 'Orchestrateur'
  | 'Qualité des données'
  | 'Provisionnement actuariel'
  | 'Deep Learning'
  | 'RAG réglementaire'
  | 'Scénarios & Stress'
  | 'Validation'
  | 'Reporting'

export type AgentStatus = 'pending' | 'running' | 'done' | 'error' | 'skipped'

export interface AgentTrace {
  agent: AgentName
  status: AgentStatus
  duration_ms: number
  input?: Record<string, unknown>
  output?: Record<string, unknown>
}

export type Provenance = 'engine' | 'rag' | 'llm'

export interface KPI {
  label: string
  base: number
  stressed: number | null
  delta: number | null
  delta_pct: number | null
  unit: string
  provenance: Provenance
}

export interface Citation {
  id: string
  doc: string
  section: string
  year: number
  score: number
  excerpt: string
}

export interface TableRow {
  method: string
  ultimate: number
  ibnr: number
  std_dev: number | null
  delta_vs_cl: number | null
  provenance: Provenance
}

export interface OriginYearRow {
  origin_year: number
  chain_ladder: number
  mack: number
  bf: number
  deep_learning: number | null
}

export interface ChartData {
  type: 'bar' | 'line' | 'waterfall' | 'tornado'
  title: string
  data: Record<string, unknown>[]
}

export interface ApiResponse {
  answer_markdown: string
  agents_trace: AgentTrace[]
  kpis: KPI[]
  tables: {
    methods: TableRow[]
    by_origin_year: OriginYearRow[]
  }
  charts: ChartData[]
  citations: Citation[]
  warnings: string[]
  needs_clarification: { question: string; options: string[] } | null
}

export interface Message {
  id: string
  role: 'user' | 'assistant'
  content: string
  response?: ApiResponse
  timestamp: Date
}

export interface Scenario {
  id: string
  name: string
  dev_factor_pct: number
  inflation_pct: number
  rate_bps: number
  result?: ApiResponse
  saved_at: Date
}
