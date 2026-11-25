import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Cell } from 'recharts'
import { useStore } from '../../store'

export function StressTab() {
  const { lastResponse } = useStore()
  const s = lastResponse?.stress

  if (!s || s.statut !== 'ok') {
    return (
      <div className="flex flex-col items-center justify-center h-full text-gray-400 gap-3">
        <div className="text-4xl">⚡</div>
        <p className="text-sm">Posez une question de stress test pour voir les résultats.</p>
        <p className="text-xs text-gray-300">ex. "inflation de 3 % à 5 %" ou "facteurs +10 %"</p>
      </div>
    )
  }

  const fmt = (v: number | null | undefined, d = 0) =>
    v == null ? '—' : v.toLocaleString('fr-FR', { maximumFractionDigits: d })

  const prov = s.provision
  const fp = s.fonds_propres_simplifies
  const be = s.best_estimate

  const waterfallData = prov ? [
    { name: 'Base', value: prov.base, fill: '#2563EB' },
    { name: 'Δ Choc', value: prov.delta, fill: prov.delta >= 0 ? '#F59E0B' : '#16A34A' },
    { name: 'Stressé', value: prov.stress, fill: '#7C3AED' },
  ] : []

  const kpis = [
    prov && { label: 'Provision totale', base: prov.base, stressed: prov.stress, delta: prov.delta, pct: prov.delta_pct, unit: 'k$' },
    be && { label: 'Best Estimate', base: be.base, stressed: be.stress, delta: be.delta, pct: be.delta_pct, unit: 'k$' },
    fp && { label: 'Fonds propres', base: fp.base, stressed: fp.stress, delta: fp.delta, pct: fp.delta_pct, unit: 'k$' },
  ].filter(Boolean) as { label: string; base: number; stressed: number; delta: number; pct: number; unit: string }[]

  return (
    <div className="p-4 space-y-5 overflow-auto h-full">
      {/* En-tête scénario */}
      <div className="bg-gradient-to-r from-orange-50 to-red-50 dark:from-orange-900/20 dark:to-red-900/20 border border-orange-200 rounded-xl p-3">
        <div className="text-xs font-semibold text-orange-700 dark:text-orange-300 uppercase tracking-wide mb-1">Scénario appliqué</div>
        <div className="font-semibold text-gray-800 dark:text-gray-100">{s.question}</div>
        {s.hypotheses && (
          <div className="text-xs text-gray-500 mt-1 font-mono">
            {JSON.stringify(s.hypotheses).replace(/[{}"]/g, '').replace(/,/g, ' · ').substring(0, 120)}
          </div>
        )}
      </div>

      {/* KPI cards */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        {kpis.map((k, i) => (
          <div key={i} className="bg-white dark:bg-gray-800 rounded-xl border p-3 space-y-1.5">
            <div className="text-xs text-gray-400 font-medium">{k.label}</div>
            <div className="flex items-end gap-2">
              <div>
                <div className="text-[10px] text-gray-400">Base</div>
                <div className="font-mono font-bold text-base">{fmt(k.base)} <span className="text-xs text-gray-400">{k.unit}</span></div>
              </div>
              <div className="text-gray-300 mb-0.5">→</div>
              <div>
                <div className="text-[10px] text-orange-400">Stressé</div>
                <div className="font-mono font-bold text-base text-orange-500">{fmt(k.stressed)} <span className="text-xs text-gray-400">{k.unit}</span></div>
              </div>
            </div>
            <div className={`text-sm font-semibold ${k.delta < 0 ? 'text-green-600' : 'text-red-600'}`}>
              {k.delta > 0 ? '+' : ''}{fmt(k.delta)} k$ ({k.pct > 0 ? '+' : ''}{k.pct?.toFixed(1)} %)
            </div>
          </div>
        ))}
      </div>

      {/* Cascade */}
      {waterfallData.length > 0 && (
        <div>
          <h3 className="font-medium text-gray-600 dark:text-gray-300 text-sm mb-2">Impact : Base → Choc → Stressé</h3>
          <ResponsiveContainer width="100%" height={180}>
            <BarChart data={waterfallData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
              <XAxis dataKey="name" tick={{ fontSize: 12 }} />
              <YAxis tick={{ fontSize: 12 }} tickFormatter={v => `${Math.round(v / 1000)}k`} />
              <Tooltip formatter={(v: number) => `${v.toLocaleString('fr-FR')} k$`} />
              <Bar dataKey="value" radius={[4, 4, 0, 0]}>
                {waterfallData.map((d, i) => <Cell key={i} fill={d.fill} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Résumé texte */}
      {s.resume_texte && (
        <div className="bg-gray-50 dark:bg-gray-800/50 rounded-xl border p-3 text-sm leading-relaxed text-gray-600 dark:text-gray-300 whitespace-pre-line">
          {s.resume_texte}
        </div>
      )}

      {/* Années sensibles */}
      {s.annees_les_plus_sensibles?.length > 0 && (
        <div className="flex items-center gap-2 text-sm">
          <span className="text-gray-500">Années les plus touchées :</span>
          {s.annees_les_plus_sensibles.map(a => (
            <span key={a} className="bg-red-100 dark:bg-red-900/30 text-red-700 dark:text-red-300 px-2 py-0.5 rounded-full text-xs font-bold">{a}</span>
          ))}
        </div>
      )}

      {/* Alertes */}
      {s.alertes?.map((a, i) => (
        <div key={i} className="flex items-start gap-2 text-xs bg-orange-50 border border-orange-200 rounded-lg px-3 py-1.5">
          <span className="text-orange-500">⚠</span><span className="text-orange-700">{a}</span>
        </div>
      ))}

      {/* Garde-fou */}
      <div className="text-xs text-gray-400 bg-gray-50 dark:bg-gray-800/30 rounded-xl border p-3">
        <strong className="text-gray-500">Garde-fou</strong> — Un choc de taux n'a pas le même effet selon la duration des actifs et passifs. Cette évaluation est une approximation et ne remplace pas une analyse Solvabilité II complète.
      </div>
    </div>
  )
}
