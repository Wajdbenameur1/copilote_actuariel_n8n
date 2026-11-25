import { useState } from 'react'
import { useStore } from '../../store'
import { clsx } from 'clsx'

export function TriangleTab() {
  const { lastResponse } = useStore()
  const [heatmap, setHeatmap] = useState(true)

  const q = lastResponse?.qualite
  const tri = q?.triangle

  if (!tri) {
    return (
      <div className="flex flex-col items-center justify-center h-full text-gray-400 gap-3">
        <div className="text-4xl">🔢</div>
        <p className="text-sm">Importez un fichier CSV/XLSX puis posez une question pour voir le triangle.</p>
        <p className="text-xs text-gray-300">ex. "faire un provisionnement GRCODE 353"</p>
      </div>
    )
  }

  const { annees, retards, valeurs } = tri
  const flat = valeurs.flat().filter((v): v is number => v !== null && !isNaN(v))
  const maxVal = flat.length ? Math.max(...flat) : 1

  const heatColor = (v: number | null) => {
    if (!heatmap || v === null) return ''
    const r = v / maxVal
    if (r > 0.85) return 'bg-red-100 dark:bg-red-900/40'
    if (r > 0.65) return 'bg-orange-100 dark:bg-orange-900/30'
    if (r > 0.45) return 'bg-yellow-50 dark:bg-yellow-900/20'
    return 'bg-green-50 dark:bg-green-900/10'
  }

  const fmt = (v: number | null) =>
    v === null || isNaN(v) ? '—' : v.toLocaleString('fr-FR', { maximumFractionDigits: 0 })

  // Facteurs de développement pondérés (Chain-Ladder)
  const factors: (number | null)[] = retards.slice(0, -1).map((_, j) => {
    let num = 0, den = 0
    annees.forEach((_, i) => {
      const v0 = valeurs[i][j]
      const v1 = valeurs[i][j + 1]
      if (v0 !== null && v1 !== null && !isNaN(v0) && !isNaN(v1) && v0 > 0) {
        num += v1; den += v0
      }
    })
    return den > 0 ? num / den : null
  })

  return (
    <div className="p-4 space-y-4 overflow-auto h-full">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <div>
          <h2 className="font-semibold text-gray-800 dark:text-gray-100">Triangle de développement</h2>
          {q && (
            <p className="text-xs text-gray-400 mt-0.5">
              GRCODE {q.grcode} · Évaluation {q.annee_evaluation} ·
              <span className={q.nb_corrections > 0 ? ' text-orange-500' : ' text-green-500'}>
                {' '}{q.nb_corrections > 0 ? `${q.nb_corrections} correction(s)` : 'Aucune correction'}
              </span>
            </p>
          )}
        </div>
        <label className="flex items-center gap-1.5 text-xs cursor-pointer">
          <input type="checkbox" checked={heatmap} onChange={e => setHeatmap(e.target.checked)} className="rounded accent-accent-500" />
          Heatmap
        </label>
      </div>

      <div className="overflow-auto rounded-xl border bg-white dark:bg-gray-900">
        <table className="text-sm w-full border-collapse">
          <thead>
            <tr className="bg-gray-50 dark:bg-gray-800">
              <th className="px-3 py-2 text-left font-semibold text-gray-500 text-xs border-b border-r">AY \ Retard</th>
              {retards.map(r => (
                <th key={r} className="px-3 py-2 text-right font-semibold text-gray-500 text-xs border-b">{r}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {annees.map((ay, i) => (
              <tr key={ay} className="hover:bg-gray-50 dark:hover:bg-gray-800/50 transition-colors">
                <td className="px-3 py-2 font-semibold text-xs text-gray-600 dark:text-gray-300 border-r bg-gray-50 dark:bg-gray-800/50">{ay}</td>
                {retards.map((_, j) => {
                  const v = valeurs[i]?.[j] ?? null
                  return (
                    <td key={j} className={clsx(
                      'px-3 py-2 text-right font-mono text-xs transition-colors',
                      heatColor(v),
                      v === null ? 'text-gray-300' : 'text-gray-700 dark:text-gray-200'
                    )}>
                      {fmt(v)}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="bg-blue-50 dark:bg-blue-900/20 border-t-2 border-blue-200">
              <td className="px-3 py-2 text-xs font-bold text-blue-700 dark:text-blue-300 border-r">Facteurs f_j</td>
              {factors.map((f, j) => (
                <td key={j} className="px-3 py-2 text-right font-mono text-xs font-bold text-blue-700 dark:text-blue-300">
                  {f !== null ? f.toFixed(4) : '—'}
                </td>
              ))}
              <td />
            </tr>
          </tfoot>
        </table>
      </div>

      {/* Journal corrections */}
      {q?.journal && q.journal.length > 0 && (
        <div className="space-y-2">
          <h3 className="text-xs font-semibold text-gray-500 uppercase tracking-wide">Journal des corrections ({q.journal.length})</h3>
          <div className="space-y-1">
            {q.journal.map((j, i) => (
              <div key={i} className="flex items-start gap-2 text-xs bg-orange-50 dark:bg-orange-900/20 border border-orange-200 dark:border-orange-700 rounded-lg px-3 py-1.5">
                <span className="text-orange-500 flex-shrink-0 mt-0.5">⚠</span>
                <span className="text-orange-700 dark:text-orange-300">
                  <strong>AY {j.survenance} / retard {j.retard}</strong> — {j.regle}
                  {j.avant !== null && <span className="text-gray-400"> ({j.avant?.toLocaleString('fr-FR')} → {j.apres?.toLocaleString('fr-FR')})</span>}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      <p className="text-xs text-gray-400 text-center">
        Unité : milliers USD · Source : données réelles GRCODE {q?.grcode}
      </p>
    </div>
  )
}
