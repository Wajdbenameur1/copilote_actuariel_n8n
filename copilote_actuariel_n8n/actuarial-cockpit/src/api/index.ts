/**
 * Couche API — appelle directement localhost:8000/orchestrer.
 * Pas de mock, pas de n8n intermédiaire : le front parle à FastAPI.
 */

const API = (import.meta.env.VITE_API_URL as string | undefined) ?? 'http://localhost:8000'

export interface OrchResponse {
  statut: string
  question: string
  agents_actives: Record<string, boolean>
  qualite: QualiteResult | null
  provisionnement: ProvResult | null
  stress: StressResult | null
  deep_learning: DLResult | null
  rag: RagResult | null
  validation: ValidationResult | null
  rapport: string
  trace: string[]
}

export interface QualiteResult {
  statut: string
  grcode: number
  assureur?: string | null
  annee_evaluation: number
  nb_corrections: number
  nb_facteurs_exclus: number
  politique: Record<string, unknown>
  journal: JournalEntry[]
  triangle: TriangleData
  triangle_long: TriangleLongRow[]
  primes: PrimeRow[]
}

export interface JournalEntry {
  triangle: string
  survenance: number
  retard: number
  avant: number | null
  apres: number | null
  regle: string
  choix_actuaire: string
  score_z?: number | null
}

export interface TriangleData {
  annees: number[]
  retards: number[]
  valeurs: (number | null)[][]
}

export interface TriangleLongRow {
  annee_survenance: number
  annee_developpement: number
  montant_cumule: number | null
}

export interface PrimeRow {
  annee_survenance: number
  prime_acquise: number
}

export interface ProvResult {
  statut: string
  ibnr_retenu_total: number
  ibnr_chain_ladder_total: number
  sp_attendu_bf: number | null
  erreur_standard_mack: number | null
  cv_mack: number | null
  backtest_erreur_relative: number | null
  alertes: string[]
  decisions: Decision[]
  journal: { etape: string; message: string }[]
}

export interface Decision {
  annee_survenance: number
  methode: string
  pct_paye: number
  ibnr: number
  ibnr_chain_ladder: number
  raison: string
}

export interface StressResult {
  statut: string
  question: string
  provision: { base: number; stress: number; delta: number; delta_pct: number } | null
  fonds_propres_simplifies: { base: number; stress: number; delta: number; delta_pct: number } | null
  best_estimate: { base: number; stress: number; delta: number; delta_pct: number } | null
  annees_les_plus_sensibles: number[]
  resume_texte: string
  alertes: string[]
  hypotheses: Record<string, unknown>
}

export interface DLResult {
  statut: string
  unite?: string
  cible?: { assureur: string; grcode: number }
  ibnr_dl_total: number | null
  ibnr_dl_min: number | null
  ibnr_dl_max: number | null
  ibnr_chain_ladder_total: number | null
  ecart_vs_chain_ladder_pct: number | null
  backtest: {
    assureurs_test: number
    wape_reserve_chain_ladder_pct: number
    wape_reserve_dl_pct: number
    gain_dl_vs_chain_ladder_pct: number
    taux_victoire_dl_pct: number
  } | null
  decisions?: {
    annee: number
    ibnr_cl: number | null
    ibnr_dl: number | null
  }[]
  alertes: string[]
  explication: string
}

export interface RagResult {
  status: string
  result: string | null
  llm: string | null
  sources: RagSource[]
  sources_citees: number[] | null
  warnings: string[]
  mode: string
}

export interface RagSource {
  corpus: string
  article: string
  titre_article: string
  texte: string
  score: number
  distance: number
}

export interface ValidationResult {
  verdict: string
  controles: { controle: string; resultat: string; detail: string }[]
}

// ── Appel principal ────────────────────────────────────────────────────────

export async function callOrchestrer(
  question: string,
  file?: File,
  grcode?: number,
  corpusPath?: string
): Promise<OrchResponse> {
  const fd = new FormData()
  fd.append('question', question)
  if (file)       fd.append('file', file)
  if (grcode)     fd.append('grcode', String(grcode))
  if (corpusPath) fd.append('corpus_path', corpusPath)

  const res = await fetch(`${API}/orchestrer`, { method: 'POST', body: fd })
  if (!res.ok) {
    const err = await res.text()
    throw new Error(`API ${res.status}: ${err.substring(0, 200)}`)
  }
  return res.json()
}

// ── Diagnostic Qualité (avant traitement) ─────────────────────────────────

export interface AnomalieItem {
  id: string
  type: string
  titre: string
  contexte: string
  explication: string
  avant: number | null
  avant_precedent?: number
  paye?: number
  score_z?: number
  borne_robuste?: number
  mediane_col?: number
  survenance: number
  retard: number
  triangle: string
  choix_possibles: string[]
  descriptions: Record<string, string>
  defaut: string
}

export async function startQualiteStep(
  file: File,
  grcode?: number
): Promise<{ type: string; session_id?: string; nb_total?: number; anomalie?: AnomalieItem; grcode_disponibles?: number[]; message?: string }> {
  const b64 = await fileToBase64(file)
  const res = await fetch(`${API}/qualite/step`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ file_b64: b64, filename: file.name, grcode }),
  })
  if (!res.ok) throw new Error(`API ${res.status}`)
  return res.json()
}

export async function submitQualiteChoice(
  sessionId: string,
  decisionId: string,
  choix: string,
  applyAll: boolean
): Promise<{ type: string; session_id?: string; nb_total?: number; idx_courant?: number; anomalie?: AnomalieItem; qualite?: QualiteResult }> {
  const res = await fetch(`${API}/qualite/step`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ session_id: sessionId, decision_id: decisionId, choix, apply_all: applyAll }),
  })
  if (!res.ok) throw new Error(`API ${res.status}`)
  return res.json()
}

async function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve((reader.result as string).split(',')[1])
    reader.onerror = reject
    reader.readAsDataURL(file)
  })
}
