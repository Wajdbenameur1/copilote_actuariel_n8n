import { useStore } from '../../store'

export function DeepLearningTab() {
  const { lastResponse } = useStore()
  const dl = lastResponse?.deep_learning

  if (!dl) {
    return (
      <div className="flex flex-col items-center justify-center h-full text-gray-400 gap-3 px-6 text-center">
        <div className="text-4xl">🧠</div>
        <p className="text-sm">Aucune estimation Deep Learning disponible.</p>
        <p className="text-xs text-gray-400">
          Importez un fichier puis demandez « comparer l’IBNR avec le Deep Learning ».
          Le calcul nécessite un corpus multi-assureurs exploitable.
        </p>
      </div>
    )
  }

  const fmt = (value: number | null | undefined, digits = 0) =>
    value == null ? '—' : value.toLocaleString('fr-FR', { maximumFractionDigits: digits })
  const pct = (value: number | null | undefined) =>
    value == null ? '—' : `${value > 0 ? '+' : ''}${value.toFixed(1)} %`
  const backtest = dl.backtest

  if (dl.statut === 'refuse') {
    return (
      <div className="flex flex-col items-center justify-center h-full text-gray-400 gap-3 px-6 text-center">
        <div className="text-4xl">🧠</div>
        <p className="text-sm">Le modèle n’a pas produit d’estimation.</p>
        <p className="text-xs">{dl.explication}</p>
        {dl.alertes.map((alert, index) => (
          <p key={index} className="text-xs text-orange-600">{alert}</p>
        ))}
      </div>
    )
  }

  return (
    <div className="p-4 space-y-5 overflow-auto h-full">
      <section className="rounded-xl border border-purple-200 bg-gradient-to-r from-purple-50 to-indigo-50 p-4 dark:from-purple-900/20 dark:to-indigo-900/20">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <div className="text-xs font-semibold uppercase tracking-wide text-purple-700 dark:text-purple-300">
              Estimation alternative de l’IBNR
            </div>
            <h2 className="mt-1 text-lg font-bold text-gray-800 dark:text-gray-100">
              Deep Learning · ensemble de réseaux MLP
            </h2>
          </div>
          <span className="rounded-full bg-white/80 px-2.5 py-1 text-xs font-medium text-purple-700 dark:bg-gray-800 dark:text-purple-300">
            {dl.statut}
          </span>
        </div>
        {dl.explication && (
          <p className="mt-3 text-sm leading-relaxed text-gray-600 dark:text-gray-300">{dl.explication}</p>
        )}
      </section>

      <section className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="rounded-xl border bg-white p-3 dark:bg-gray-800">
          <div className="mb-1 text-xs text-gray-400">IBNR estimé par le modèle</div>
          <div className="font-mono text-xl font-bold text-purple-700 dark:text-purple-300">
            {fmt(dl.ibnr_dl_total)} <span className="text-xs font-normal text-gray-400">k$</span>
          </div>
        </div>
        <div className="rounded-xl border bg-white p-3 dark:bg-gray-800">
          <div className="mb-1 text-xs text-gray-400">Fourchette de l’estimation</div>
          <div className="font-mono text-lg font-bold text-gray-700 dark:text-gray-200">
            {fmt(dl.ibnr_dl_min)} – {fmt(dl.ibnr_dl_max)} <span className="text-xs font-normal text-gray-400">k$</span>
          </div>
        </div>
        <div className="rounded-xl border bg-white p-3 dark:bg-gray-800">
          <div className="mb-1 text-xs text-gray-400">Écart vs Chain-Ladder</div>
          <div className="font-mono text-xl font-bold text-gray-700 dark:text-gray-200">
            {pct(dl.ecart_vs_chain_ladder_pct)}
          </div>
          <div className="mt-1 text-xs text-gray-400">Référence CL : {fmt(dl.ibnr_chain_ladder_total)} k$</div>
        </div>
      </section>

      {backtest && (
        <section>
          <h3 className="mb-2 text-sm font-medium text-gray-600 dark:text-gray-300">
            Backtest historique · {backtest.assureurs_test} assureur(s) testés
          </h3>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {[
              { label: 'WAPE réserve · Deep Learning', value: `${fmt(backtest.wape_reserve_dl_pct, 1)} %` },
              { label: 'WAPE réserve · Chain-Ladder', value: `${fmt(backtest.wape_reserve_chain_ladder_pct, 1)} %` },
              { label: 'Gain DL vs CL', value: pct(backtest.gain_dl_vs_chain_ladder_pct) },
              { label: 'Victoires du modèle', value: `${fmt(backtest.taux_victoire_dl_pct, 1)} %` },
            ].map(metric => (
              <div key={metric.label} className="rounded-xl border bg-white p-3 dark:bg-gray-800">
                <div className="mb-1 text-xs text-gray-400">{metric.label}</div>
                <div className="font-mono font-semibold text-gray-800 dark:text-gray-100">{metric.value}</div>
              </div>
            ))}
          </div>
          <p className="mt-2 text-xs text-gray-400">
            Le WAPE mesure l’erreur absolue pondérée ; une valeur plus faible indique un meilleur ajustement sur le backtest.
          </p>
        </section>
      )}

      {dl.alertes.length > 0 && (
        <section className="space-y-1">
          <h3 className="text-sm font-medium text-orange-700 dark:text-orange-300">Points de vigilance</h3>
          {dl.alertes.map((alert, index) => (
            <div key={index} className="rounded-lg border border-orange-200 bg-orange-50 px-3 py-2 text-xs text-orange-700 dark:bg-orange-900/20 dark:text-orange-300">
              ⚠ {alert}
            </div>
          ))}
        </section>
      )}

      <p className="rounded-xl border bg-gray-50 p-3 text-xs leading-relaxed text-gray-500 dark:bg-gray-800/50 dark:text-gray-400">
        Cette estimation est une comparaison avec les méthodes actuarielles classiques, pas un remplacement automatique
        de la provision retenue. Elle dépend de la disponibilité et de la qualité du corpus d’entraînement et doit être
        validée par un actuaire.
      </p>
    </div>
  )
}
