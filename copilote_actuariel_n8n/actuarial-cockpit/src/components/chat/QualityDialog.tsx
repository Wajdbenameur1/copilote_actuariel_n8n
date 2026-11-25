import { useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { AlertTriangle, ChevronRight, Zap } from 'lucide-react'
import { startQualiteStep, submitQualiteChoice, callOrchestrer } from '../../api'
import type { AnomalieItem } from '../../api'

const API_URL = (import.meta.env.VITE_API_URL as string | undefined) ?? 'http://localhost:8000'

interface Props {
  file: File
  onComplete: (qualiteResult: Record<string, unknown>, grcode: number | null) => void
  onCancel: () => void
}

export function QualityDialog({ file, onComplete, onCancel }: Props) {
  const [phase, setPhase] = useState<'start' | 'grcode' | 'dialogue' | 'done'>('start')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const [sessionId, setSessionId] = useState<string | null>(null)
  const [grcode, setGrcode] = useState<number | null>(null)
  const [grcodeOptions, setGrcodeOptions] = useState<number[]>([])
  const [anomalie, setAnomalie] = useState<AnomalieItem | null>(null)
  const [nbTotal, setNbTotal] = useState(0)
  const [idxCourant, setIdxCourant] = useState(0)
  const [applyAll, setApplyAll] = useState(false)

  const startAnalysis = async (gc?: number) => {
    setLoading(true); setError(null)
    try {
      const r = await startQualiteStep(file, gc)
      if (r.type === 'choix_grcode') {
        setGrcodeOptions(r.grcode_disponibles ?? [])
        setPhase('grcode')
      } else if (r.type === 'anomalie' && r.anomalie) {
        setSessionId(r.session_id ?? null)
        setNbTotal(r.nb_total ?? 0)
        setIdxCourant(0)
        setAnomalie(r.anomalie)
        setPhase('dialogue')
      } else if (r.type === 'resultat') {
        onComplete(r.qualite as Record<string, unknown> ?? {}, gc ?? null)
      }
    } catch (e) { setError((e as Error).message) }
    setLoading(false)
  }

  const submitChoice = async (choix: string) => {
    if (!anomalie || !sessionId) return
    setLoading(true)
    try {
      const r = await submitQualiteChoice(sessionId, anomalie.id, choix, applyAll)
      setApplyAll(false)
      if (r.type === 'anomalie' && r.anomalie) {
        setIdxCourant(r.idx_courant ?? idxCourant + 1)
        setAnomalie(r.anomalie)
      } else if (r.type === 'resultat') {
        onComplete(r.qualite as Record<string, unknown> ?? {}, grcode)
      }
    } catch (e) { setError((e as Error).message) }
    setLoading(false)
  }

  const applyDefault = async () => {
    setLoading(true)
    try {
      const fd = new FormData()
      fd.append('file', file)
      if (grcode) fd.append('grcode', String(grcode))
      const res = await fetch(`${API_URL}/qualite`, { method: 'POST', body: fd })
      const data = await res.json()
      onComplete(data, grcode)
    } catch (e) { setError((e as Error).message) }
    setLoading(false)
  }

  // ── Phase démarrage ──────────────────────────────────────────────────────
  if (phase === 'start') {
    return (
      <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
        className="bg-white dark:bg-gray-800 rounded-2xl border shadow-sm p-4 space-y-3">
        <div className="flex items-center gap-2">
          <span className="text-lg">🔍</span>
          <div>
            <div className="font-semibold text-sm">Agent Qualité des données</div>
            <div className="text-xs text-gray-400">{file.name} · {(file.size / 1024).toFixed(1)} Ko</div>
          </div>
        </div>
        <p className="text-sm text-gray-600 dark:text-gray-300">
          Choisissez comment traiter les anomalies détectées :
        </p>
        {file.name.toLowerCase().endsWith('.pdf') && (
          <p className="text-xs text-gray-500 dark:text-gray-400">
            Pour un PDF, l’agent extrait les tableaux de données. Le document doit contenir un tableau exploitable ;
            les PDF scannés sans texte sélectionnable ne sont pas pris en charge.
          </p>
        )}
        <div className="flex gap-2 flex-wrap">
          <button onClick={() => startAnalysis()} disabled={loading}
            className="flex items-center gap-1.5 bg-accent-500 hover:bg-accent-600 text-white px-4 py-2 rounded-xl text-sm font-medium transition-colors disabled:opacity-50">
            {loading ? <><span className="animate-spin">⏳</span> Analyse…</> : '🎯 Mode interactif (recommandé)'}
          </button>
          <button onClick={applyDefault} disabled={loading}
            className="flex items-center gap-1.5 border hover:bg-gray-50 dark:hover:bg-gray-700 px-4 py-2 rounded-xl text-sm transition-colors disabled:opacity-50">
            <Zap size={13} /> Politique par défaut
          </button>
          <button onClick={onCancel} className="text-gray-400 hover:text-gray-600 px-3 py-2 text-sm">Annuler</button>
        </div>
        {error && <div className="text-xs text-red-500 bg-red-50 rounded-lg p-2">❌ {error}</div>}
      </motion.div>
    )
  }

  // ── Phase choix GRCODE ───────────────────────────────────────────────────
  if (phase === 'grcode') {
    return (
      <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
        className="bg-white dark:bg-gray-800 rounded-2xl border shadow-sm p-4 space-y-3">
        <div className="font-semibold text-sm">🏢 Plusieurs assureurs détectés</div>
        <p className="text-sm text-gray-500">Le fichier contient {grcodeOptions.length} assureurs. Sélectionnez-en un :</p>
        <div className="flex flex-wrap gap-2">
          {grcodeOptions.map(g => (
            <button key={g} onClick={() => { setGrcode(g); startAnalysis(g) }}
              disabled={loading}
              className="px-3 py-2 rounded-xl border text-sm font-mono hover:border-accent-500 hover:bg-accent-50 transition-colors disabled:opacity-50">
              GRCODE {g}
            </button>
          ))}
        </div>
        {error && <div className="text-xs text-red-500">❌ {error}</div>}
      </motion.div>
    )
  }

  // ── Phase dialogue anomalie ──────────────────────────────────────────────
  if (phase === 'dialogue' && anomalie) {
    const pct = nbTotal > 0 ? (idxCourant / nbTotal) * 100 : 0
    return (
      <motion.div key={anomalie.id} initial={{ opacity: 0, x: 10 }} animate={{ opacity: 1, x: 0 }}
        className="bg-white dark:bg-gray-800 rounded-2xl border shadow-sm p-4 space-y-3">

        {/* En-tête */}
        <div className="flex items-start justify-between gap-2">
          <div>
            <div className="font-semibold text-sm">{anomalie.titre}</div>
            <div className="text-xs text-gray-400">{anomalie.triangle} · AY {anomalie.survenance} · Retard {anomalie.retard}</div>
          </div>
          <span className="text-xs text-gray-400 flex-shrink-0">{idxCourant + 1}/{nbTotal}</span>
        </div>

        {/* Progression */}
        <div>
          <div className="w-full bg-gray-100 dark:bg-gray-700 rounded-full h-1.5">
            <div className="bg-accent-500 h-1.5 rounded-full transition-all" style={{ width: `${pct}%` }} />
          </div>
        </div>

        {/* Contexte */}
        <div className="bg-orange-50 dark:bg-orange-900/20 border border-orange-200 dark:border-orange-800 rounded-xl p-3 space-y-2">
          <div className="flex items-start gap-2">
            <AlertTriangle size={13} className="text-orange-500 flex-shrink-0 mt-0.5" />
            <div>
              <div className="text-sm font-medium text-orange-800 dark:text-orange-200">{anomalie.contexte}</div>
              <div className="text-xs text-orange-600 dark:text-orange-300 mt-1">{anomalie.explication}</div>
            </div>
          </div>
          {/* Valeurs contextuelles */}
          <div className="font-mono text-xs bg-white dark:bg-gray-900 rounded-lg p-2 flex flex-wrap gap-3">
            {anomalie.type === 'extremes' ? (
              <>
                <span><span className="text-gray-400">Facteur : </span><strong>{anomalie.avant}</strong></span>
                <span><span className="text-gray-400">Médiane : </span>{anomalie.mediane_col}</span>
                <span><span className="text-gray-400">Borne : </span>{anomalie.borne_robuste}</span>
                <span><span className="text-gray-400">z = </span><strong className="text-orange-500">{anomalie.score_z}</strong></span>
              </>
            ) : anomalie.avant !== null ? (
              <>
                <span><span className="text-gray-400">Valeur : </span><strong>{anomalie.avant?.toLocaleString('fr-FR')}</strong></span>
                {anomalie.avant_precedent && <span><span className="text-gray-400">Précédente : </span>{anomalie.avant_precedent?.toLocaleString('fr-FR')}</span>}
                {anomalie.paye && <span><span className="text-gray-400">Payé : </span>{anomalie.paye?.toLocaleString('fr-FR')}</span>}
              </>
            ) : <span className="text-gray-400">Valeur manquante</span>}
          </div>
        </div>

        {/* Question */}
        <div className="text-sm font-medium text-gray-700 dark:text-gray-200">Quel traitement appliquer ?</div>

        {/* Choix */}
        <div className="flex flex-col gap-1.5">
          {anomalie.choix_possibles.map(choix => (
            <button key={choix} onClick={() => !loading && submitChoice(choix)} disabled={loading}
              className={`flex items-center justify-between px-3 py-2.5 rounded-xl border text-sm text-left transition-all hover:border-accent-400 hover:bg-accent-50 dark:hover:bg-accent-900/10 disabled:opacity-50 ${choix === anomalie.defaut ? 'border-accent-300 bg-accent-50/50 dark:bg-accent-900/10' : 'border-gray-200 dark:border-gray-700'}`}>
              <div className="min-w-0">
                <span className="font-medium">{choix}</span>
                {choix === anomalie.defaut && <span className="ml-2 text-xs text-accent-500">← défaut</span>}
                <div className="text-xs text-gray-400 mt-0.5 truncate">{anomalie.descriptions[choix]}</div>
              </div>
              <ChevronRight size={13} className="text-gray-300 flex-shrink-0 ml-2" />
            </button>
          ))}
        </div>

        {/* Appliquer à tous */}
        <label className="flex items-center gap-2 text-xs text-gray-500 cursor-pointer">
          <input type="checkbox" checked={applyAll} onChange={e => setApplyAll(e.target.checked)} className="rounded accent-accent-500" />
          Appliquer ce choix à tous les cas "{anomalie.titre}" similaires
        </label>

        {/* Actions rapides */}
        <div className="flex items-center gap-3 pt-1 border-t text-xs">
          <button onClick={() => submitChoice(anomalie.defaut)} disabled={loading}
            className="text-accent-600 hover:underline flex items-center gap-1">
            ✓ Tout accepter (défaut)
          </button>
          <button onClick={applyDefault} disabled={loading}
            className="text-gray-400 hover:text-gray-600 ml-auto">
            ⚡ Politique auto
          </button>
        </div>

        {error && <div className="text-xs text-red-500 bg-red-50 rounded-lg p-2">❌ {error}</div>}
        {loading && <div className="text-xs text-gray-400 animate-pulse">⏳ Traitement…</div>}
      </motion.div>
    )
  }

  return null
}
