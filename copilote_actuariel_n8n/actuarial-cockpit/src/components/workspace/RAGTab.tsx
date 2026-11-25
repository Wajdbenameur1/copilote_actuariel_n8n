import { useStore } from '../../store'
import { BookOpen, Star } from 'lucide-react'

export function RAGTab() {
  const { lastResponse } = useStore()
  const rag = lastResponse?.rag

  if (!rag || rag.status !== 'ok') {
    return (
      <div className="flex flex-col items-center justify-center h-full text-gray-400 gap-3">
        <BookOpen size={36} className="opacity-30" />
        <p className="text-sm">Posez une question réglementaire pour voir les sources.</p>
        <p className="text-xs text-gray-300">ex. "marge de risque et SCR" ou "best estimate Solvabilité II"</p>
        {rag?.status === 'no_source' && (
          <div className="bg-orange-50 border border-orange-200 rounded-xl px-3 py-2 text-xs text-orange-700">
            Aucune source trouvée dans le corpus réglementaire pour cette question.
          </div>
        )}
      </div>
    )
  }

  const scoreColor = (s: number) => s > 3 ? 'text-green-600' : s > 1 ? 'text-blue-600' : 'text-gray-400'

  return (
    <div className="p-4 space-y-4 overflow-auto h-full">
      <div className="flex items-center justify-between">
        <h2 className="font-semibold text-gray-800 dark:text-gray-100">Sources RAG réglementaires</h2>
        <div className="flex items-center gap-2 text-xs text-gray-400">
          <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${rag.mode === 'complet' ? 'bg-green-100 text-green-700' : 'bg-yellow-100 text-yellow-700'}`}>
            {rag.mode}
          </span>
          <span>{rag.sources?.length ?? 0} passage(s)</span>
          {rag.llm && <span className="bg-purple-100 text-purple-700 px-2 py-0.5 rounded-full">LLM: {rag.llm.split(':')[0]}</span>}
        </div>
      </div>

      {/* Réponse LLM */}
      {rag.result && (
        <div className="bg-accent-50 dark:bg-accent-900/20 border border-accent-200 rounded-xl p-4">
          <div className="text-xs font-semibold text-accent-600 dark:text-accent-400 uppercase tracking-wide mb-2">Réponse rédigée</div>
          <div className="text-sm text-gray-700 dark:text-gray-200 leading-relaxed whitespace-pre-wrap">{rag.result}</div>
        </div>
      )}

      {/* Sources */}
      <div className="space-y-3">
        {rag.sources?.map((s, i) => {
          const isCited = rag.sources_citees?.includes(i + 1)
          return (
            <div key={i} className={`bg-white dark:bg-gray-800 rounded-xl border p-3 space-y-2 transition-all ${isCited ? 'border-accent-300 dark:border-accent-700' : ''}`}>
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2 flex-wrap">
                  {isCited && (
                    <span className="bg-accent-500 text-white text-xs font-bold px-1.5 py-0.5 rounded-full">[{(rag.sources_citees?.indexOf(i + 1) ?? 0) + 1}]</span>
                  )}
                  <span className="text-sm font-semibold text-accent-600 dark:text-accent-400">{s.corpus}</span>
                  <span className="text-xs bg-gray-100 dark:bg-gray-700 px-2 py-0.5 rounded-full text-gray-500">Art. {s.article}</span>
                  {s.titre_article && (
                    <span className="text-xs text-gray-400">{s.titre_article.substring(0, 50)}</span>
                  )}
                </div>
                <div className="flex items-center gap-1 flex-shrink-0">
                  <Star size={11} className={scoreColor(s.score)} />
                  <span className={`text-xs font-mono ${scoreColor(s.score)}`}>{s.score.toFixed(2)}</span>
                </div>
              </div>
              <p className="text-sm text-gray-600 dark:text-gray-300 leading-relaxed bg-gray-50 dark:bg-gray-900/50 rounded-lg p-2 border-l-2 border-accent-400">
                {s.texte.substring(0, 250)}{s.texte.length > 250 && '…'}
              </p>
            </div>
          )
        })}
      </div>

      {/* Warnings */}
      {rag.warnings?.map((w, i) => (
        <div key={i} className="text-xs text-orange-600 bg-orange-50 border border-orange-200 rounded-lg px-3 py-1.5">⚠ {w}</div>
      ))}
    </div>
  )
}
