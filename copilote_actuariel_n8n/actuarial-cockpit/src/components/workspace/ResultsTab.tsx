import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts'
import { useStore } from '../../store'

const COLORS = { 'Chain-Ladder': '#2563EB', 'BF (retenu)': '#7C3AED', 'Deep Learning': '#DC2626' }

export function ResultsTab() {
  const { lastResponse } = useStore()
  const p = lastResponse?.provisionnement
  const dl = lastResponse?.deep_learning

  if (!p) {
    return (
      <div className="flex flex-col items-center justify-center h-full text-gray-400 gap-3">
        <div className="text-4xl">📊</div>
        <p className="text-sm">Lancez une analyse de provisionnement pour voir les résultats.</p>
        <p className="text-xs text-gray-300">ex. "faire un provisionnement GRCODE 353"</p>
      </div>
    )
  }

  const fmt = (v: number | null | undefined, d = 0) =>
    v == null ? '—' : v.toLocaleString('fr-FR', { maximumFractionDigits: d })

  // Données pour le graphique barres par année
  const byYear = p.decisions?.map(d => ({
    year: String(d.annee_survenance),
    'Chain-Ladder': Math.round(d.ibnr_chain_ladder),
    'BF (retenu)': Math.round(d.ibnr),
  })) ?? []

  // Tableau des méthodes
  const methods = [
    {
      name: 'Chain-Ladder',
      ibnr: p.ibnr_chain_ladder_total,
      std: p.erreur_standard_mack,
      delta: 0,
      color: '#2563EB',
    },
    {
      name: 'Retenu (CL/BF)',
      ibnr: p.ibnr_retenu_total,
      std: null,
      delta: p.ibnr_retenu_total - p.ibnr_chain_ladder_total,
      color: '#7C3AED',
    },
    ...(dl?.ibnr_dl_total != null ? [{
      name: 'Deep Learning',
      ibnr: dl.ibnr_dl_total,
      std: null,
      delta: dl.ecart_vs_chain_ladder_pct,
      color: '#DC2626',
    }] : []),
  ]

  return (
    <div className="p-4 space-y-5 overflow-auto h-full">
      {/* KPI principal */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div className="bg-white dark:bg-gray-800 rounded-xl border p-3">
          <div className="text-xs text-gray-400 mb-1">IBNR retenu total</div>
          <div className="text-xl font-bold font-mono text-accent-600">{fmt(p.ibnr_retenu_total)} <span className="text-xs text-gray-400">k$</span></div>
          <div className="text-xs text-gray-400 mt-1">CL seul : {fmt(p.ibnr_chain_ladder_total)}</div>
        </div>
        <div className="bg-white dark:bg-gray-800 rounded-xl border p-3">
          <div className="text-xs text-gray-400 mb-1">S/P attendu (BF)</div>
          <div className="text-xl font-bold font-mono">{p.sp_attendu_bf != null ? (p.sp_attendu_bf * 100).toFixed(1) + ' %' : '—'}</div>
        </div>
        <div className="bg-white dark:bg-gray-800 rounded-xl border p-3">
          <div className="text-xs text-gray-400 mb-1">CV Mack</div>
          <div className={`text-xl font-bold font-mono ${(p.cv_mack ?? 0) > 0.15 ? 'text-orange-500' : 'text-green-600'}`}>
            {p.cv_mack != null ? (p.cv_mack * 100).toFixed(1) + ' %' : '—'}
          </div>
        </div>
        <div className="bg-white dark:bg-gray-800 rounded-xl border p-3">
          <div className="text-xs text-gray-400 mb-1">Backtest erreur</div>
          <div className={`text-xl font-bold font-mono ${(p.backtest_erreur_relative ?? 0) > 0.1 ? 'text-orange-500' : 'text-green-600'}`}>
            {p.backtest_erreur_relative != null ? (p.backtest_erreur_relative * 100).toFixed(1) + ' %' : '—'}
          </div>
        </div>
      </div>

      {/* Tableau méthodes */}
      <div>
        <h3 className="font-medium text-gray-600 dark:text-gray-300 text-sm mb-2">Comparaison des méthodes</h3>
        <div className="overflow-auto rounded-xl border">
          <table className="w-full text-sm">
            <thead className="bg-gray-50 dark:bg-gray-800">
              <tr>
                {['Méthode', 'IBNR (k$)', 'Écart vs CL', 'Statut'].map(h => (
                  <th key={h} className="px-3 py-2 text-xs font-semibold text-gray-500 text-right first:text-left">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {methods.map(m => (
                <tr key={m.name} className="border-t hover:bg-gray-50 dark:hover:bg-gray-800/50">
                  <td className="px-3 py-2 font-medium" style={{ borderLeft: `3px solid ${m.color}` }}>{m.name}</td>
                  <td className="px-3 py-2 text-right font-mono font-semibold">{fmt(m.ibnr)}</td>
                  <td className="px-3 py-2 text-right font-mono">
                    {m.delta === 0 ? <span className="text-gray-400 text-xs">référence</span> :
                      <span className={m.delta < 0 ? 'text-green-600' : 'text-orange-500'}>
                        {m.delta > 0 ? '+' : ''}{fmt(m.delta, 1)}{Math.abs(m.delta) < 100 ? ' %' : ' k$'}
                      </span>
                    }
                  </td>
                  <td className="px-3 py-2 text-right">
                    <span className={`inline-block px-2 py-0.5 rounded-full text-xs font-medium ${p.statut === 'ok' ? 'bg-green-100 text-green-700' : 'bg-orange-100 text-orange-700'}`}>
                      {p.statut}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Graphique IBNR par année */}
      {byYear.length > 0 && (
        <div>
          <h3 className="font-medium text-gray-600 dark:text-gray-300 text-sm mb-2">IBNR par année de survenance</h3>
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={byYear} margin={{ top: 5, right: 20, bottom: 5, left: 10 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
              <XAxis dataKey="year" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} tickFormatter={v => `${Math.round(v / 1000)}k`} />
              <Tooltip formatter={(v: number) => `${v.toLocaleString('fr-FR')} k$`} />
              <Legend />
              <Bar dataKey="Chain-Ladder" fill="#2563EB" radius={[3, 3, 0, 0]} />
              <Bar dataKey="BF (retenu)" fill="#7C3AED" radius={[3, 3, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Décisions par année */}
      {p.decisions && p.decisions.length > 0 && (
        <div>
          <h3 className="font-medium text-gray-600 dark:text-gray-300 text-sm mb-2">Décisions par année de survenance</h3>
          <div className="overflow-auto rounded-xl border">
            <table className="w-full text-xs">
              <thead className="bg-gray-50 dark:bg-gray-800">
                <tr>
                  {['AY', 'Méthode', '% payé', 'IBNR retenu', 'IBNR CL', 'Raison'].map(h => (
                    <th key={h} className="px-2 py-1.5 text-gray-500 font-medium text-right first:text-left">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {p.decisions.map(d => (
                  <tr key={d.annee_survenance} className="border-t hover:bg-gray-50 dark:hover:bg-gray-800/30">
                    <td className="px-2 py-1.5 font-semibold">{d.annee_survenance}</td>
                    <td className="px-2 py-1.5">
                      <span className={`px-1.5 py-0.5 rounded text-xs font-medium ${d.methode === 'chain_ladder' ? 'bg-blue-100 text-blue-700' : 'bg-purple-100 text-purple-700'}`}>
                        {d.methode}
                      </span>
                    </td>
                    <td className="px-2 py-1.5 text-right font-mono">{(d.pct_paye * 100).toFixed(0)} %</td>
                    <td className="px-2 py-1.5 text-right font-mono font-semibold">{fmt(d.ibnr)}</td>
                    <td className="px-2 py-1.5 text-right font-mono text-gray-400">{fmt(d.ibnr_chain_ladder)}</td>
                    <td className="px-2 py-1.5 text-gray-400 max-w-xs truncate">{d.raison}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* DL */}
      {dl && dl.statut !== 'refuse' && dl.ibnr_dl_total != null && (
        <div className="bg-purple-50 dark:bg-purple-900/20 border border-purple-200 rounded-xl p-3 text-sm">
          <div className="font-semibold text-purple-800 dark:text-purple-200 mb-1">🧠 Deep Learning — statut : {dl.statut}</div>
          <div className="text-purple-700 dark:text-purple-300">
            IBNR DL = <strong>{fmt(dl.ibnr_dl_total)} k$</strong>
            {' '}(fourchette {fmt(dl.ibnr_dl_min)}–{fmt(dl.ibnr_dl_max)})
            {dl.ecart_vs_chain_ladder_pct != null && <span> · écart vs CL : <strong>{dl.ecart_vs_chain_ladder_pct > 0 ? '+' : ''}{dl.ecart_vs_chain_ladder_pct.toFixed(1)} %</strong></span>}
          </div>
          {dl.alertes?.map((a, i) => (
            <div key={i} className="text-xs text-orange-600 mt-1">⚠ {a}</div>
          ))}
        </div>
      )}

      {/* Alertes */}
      {p.alertes?.length > 0 && (
        <div className="space-y-1">
          {p.alertes.map((a, i) => (
            <div key={i} className="flex items-start gap-2 text-xs bg-orange-50 border border-orange-200 rounded-lg px-3 py-1.5">
              <span className="text-orange-500">⚠</span>
              <span className="text-orange-700">{a}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
