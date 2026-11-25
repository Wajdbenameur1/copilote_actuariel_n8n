import { motion } from 'framer-motion'
import { Clock, XCircle, ArrowRight } from 'lucide-react'
import type { Message } from '../../store'
import { useStore } from '../../store'
import type { OrchResponse } from '../../api'
import { clsx } from 'clsx'

// ── Bouton GRCODE cliquable ───────────────────────────────────────────────
function GrcodeButton({ code, question }: { code: number; question: string }) {
  const { sendMsg, setGrcode } = useStore()
  return (
    <button
      onClick={() => { setGrcode(code); sendMsg(question || 'faire le provisionnement', undefined, code) }}
      className="px-4 py-2 rounded-xl border-2 border-accent-300 bg-accent-50 dark:bg-accent-900/20 text-accent-700 dark:text-accent-300 text-sm font-bold font-mono hover:bg-accent-100 dark:hover:bg-accent-900/40 hover:border-accent-500 transition-all">
      GRCODE {code}
    </button>
  )
}

// ── Trace des agents ────────────────────────────────────────────────────────
const AGENT_COLORS: Record<string, string> = {
  qualite:         'bg-orange-500',
  provisionnement: 'bg-blue-600',
  stress:          'bg-red-500',
  deep_learning:   'bg-purple-600',
  rag:             'bg-violet-600',
}
const AGENT_LABELS: Record<string, string> = {
  qualite:         'Qualité',
  provisionnement: 'Provisionnement',
  stress:          'Stress',
  deep_learning:   'Deep Learning',
  rag:             'RAG',
}

function AgentFrise({ response }: { response: OrchResponse }) {
  const actifs = Object.entries(response.agents_actives ?? {}).filter(([, v]) => v).map(([k]) => k)
  if (!actifs.length) return null
  return (
    <div className="flex items-center gap-1 flex-wrap">
      <span className="text-xs text-gray-400 mr-1">Agents :</span>
      {actifs.map((a, i) => (
        <span key={a} className="flex items-center gap-1">
          {i > 0 && <ArrowRight size={10} className="text-gray-300" />}
          <span className={clsx('px-2 py-0.5 rounded-full text-white text-[10px] font-medium', AGENT_COLORS[a] ?? 'bg-gray-500')}>
            ✓ {AGENT_LABELS[a] ?? a}
          </span>
        </span>
      ))}
      <span className={clsx(
        'ml-1 px-2 py-0.5 rounded-full text-[10px] font-bold',
        response.statut === 'VALIDE' ? 'bg-green-100 text-green-700' :
        response.statut === 'VALIDE_AVEC_RESERVES' ? 'bg-yellow-100 text-yellow-700' :
        'bg-red-100 text-red-700'
      )}>
        {response.statut}
      </span>
    </div>
  )
}

// ── Rendu du rapport texte ───────────────────────────────────────────────────
function RapportText({ text }: { text: string }) {
  if (!text) return null
  const lines = text.split('\n')
  return (
    <div className="space-y-1 text-sm">
      {lines.map((line, i) => {
        if (!line.trim()) return <div key={i} className="h-1" />
        // Sections avec []
        if (/^\[(Qualité|Provisionnement|Stress|Deep Learning|RAG|Validation)/.test(line)) {
          return (
            <div key={i} className="font-semibold text-gray-700 dark:text-gray-200 border-l-2 border-accent-400 pl-2 mt-2">
              {line}
            </div>
          )
        }
        // Agents activés
        if (line.startsWith('Agents activés')) {
          return <div key={i} className="text-xs text-accent-600 dark:text-accent-400 font-medium">{line}</div>
        }
        // Question
        if (line.startsWith('Question :')) {
          return <div key={i} className="font-medium text-gray-800 dark:text-gray-100">{line}</div>
        }
        // Indentés (AY, ALERTE)
        if (line.startsWith('  ')) {
          return <div key={i} className="pl-3 text-xs text-gray-500 dark:text-gray-400">{line.trim()}</div>
        }
        // Aide à la décision
        if (line.startsWith('Aide à la décision')) {
          return <div key={i} className="text-xs italic text-gray-400 mt-2 pt-2 border-t">{line}</div>
        }
        return <div key={i} className="text-gray-600 dark:text-gray-300">{line}</div>
      })}
    </div>
  )
}

// ── Composant principal ──────────────────────────────────────────────────────
interface Props { msg: Message }

export function MessageBubble({ msg }: Props) {
  // Message utilisateur
  if (msg.role === 'user') {
    return (
      <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
        className="flex justify-end">
        <div className="max-w-lg bg-accent-500 text-white rounded-2xl rounded-tr-sm px-4 py-2.5 text-sm leading-relaxed shadow-sm">
          {msg.content}
        </div>
      </motion.div>
    )
  }

  // Message système — sélecteur GRCODE ou info
  if (msg.role === 'system') {
    // Sélecteur de GRCODE
    if (msg.content.startsWith('__GRCODE_SELECT__::')) {
      const parts = msg.content.split('::')
      const codes: number[] = JSON.parse(parts[1])
      const originalQuestion = parts[2] ?? ''
      return (
        <motion.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}
          className="flex gap-3 items-start">
          <div className="w-8 h-8 rounded-full bg-navy-500 text-white flex items-center justify-center text-sm flex-shrink-0">🎯</div>
          <div className="bg-white dark:bg-gray-800 rounded-2xl rounded-tl-sm border px-4 py-3 shadow-sm space-y-3 max-w-sm">
            <div className="text-sm font-medium text-gray-700 dark:text-gray-200">
              🏢 Le fichier contient <strong>{codes.length} assureurs</strong>. Pour quel GRCODE souhaitez-vous l'analyse ?
            </div>
            <div className="flex flex-wrap gap-2">
              {codes.map(c => (
                <GrcodeButton key={c} code={c} question={originalQuestion} />
              ))}
            </div>
          </div>
        </motion.div>
      )
    }
    // Message système simple
    return (
      <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }}
        className="flex justify-center">
        <div className="text-xs text-gray-400 bg-gray-100 dark:bg-gray-800 px-3 py-1.5 rounded-full">
          {msg.content}
        </div>
      </motion.div>
    )
  }

  // Erreur
  if (msg.error) {
    return (
      <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
        className="flex gap-3 items-start">
        <div className="w-8 h-8 rounded-full bg-red-100 text-red-500 flex items-center justify-center flex-shrink-0">
          <XCircle size={16} />
        </div>
        <div className="bg-red-50 dark:bg-red-900/20 border border-red-200 rounded-2xl rounded-tl-sm px-4 py-3 text-sm text-red-700 dark:text-red-300 max-w-lg">
          <div className="font-semibold mb-1">Erreur de connexion</div>
          <div className="text-xs font-mono">{msg.error}</div>
          <div className="text-xs mt-2 text-red-500">Vérifiez que l'API tourne sur <code>localhost:8000</code></div>
        </div>
      </motion.div>
    )
  }

  // Réponse assistant
  const r = msg.response
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
      className="flex gap-3 items-start">
      <div className="w-8 h-8 rounded-full bg-navy-500 text-white flex items-center justify-center text-sm flex-shrink-0 mt-0.5">🎯</div>
      <div className="flex-1 space-y-2 min-w-0">

        {/* Trace des agents */}
        {r && <AgentFrise response={r} />}

        {/* Rapport */}
        <div className="bg-white dark:bg-gray-800 rounded-2xl rounded-tl-sm border px-4 py-3 shadow-sm">
          {msg.content ? (
            <RapportText text={msg.content} />
          ) : (
            <span className="text-gray-400 text-sm italic">Aucune réponse texte.</span>
          )}
        </div>

        {/* Horodatage */}
        <div className="flex items-center gap-1 text-xs text-gray-400 pl-1">
          <Clock size={10} />
          {msg.timestamp.toLocaleTimeString('fr-FR')}
        </div>
      </div>
    </motion.div>
  )
}
