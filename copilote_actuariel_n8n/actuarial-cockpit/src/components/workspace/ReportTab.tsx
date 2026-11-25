import { useMemo, useState } from 'react'
import {
  Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { Check, Copy, Download } from 'lucide-react'
import type { OrchResponse } from '../../api'
import { useStore } from '../../store'

const fmt = (value: number | null | undefined, digits = 0) =>
  value == null || !Number.isFinite(value)
    ? '—'
    : value.toLocaleString('fr-FR', { maximumFractionDigits: digits })

const fmtPct = (value: number | null | undefined, digits = 1) =>
  value == null || !Number.isFinite(value)
    ? '—'
    : `${value > 0 ? '+' : ''}${value.toFixed(digits)} %`

function markdownReport(
  insurer: string,
  evaluationYear: number | undefined,
  question: string,
  response: OrchResponse | null,
  yearly: { year: number; cl: number | null; retained: number | null; dl: number | null }[],
) {
  const lines = [
    '# Rapport actuariel',
    '',
    `- Assureur : ${insurer}`,
    `- Année d’évaluation : ${evaluationYear ?? '—'}`,
    `- Date de génération : ${new Date().toLocaleString('fr-FR')}`,
    `- Question : ${question || '—'}`,
    `- Verdict : ${response?.validation?.verdict ?? response?.statut ?? '—'}`,
    '',
    '## Provisionnement',
  ]
  const p = response?.provisionnement
  if (p) {
    lines.push(
      `- IBNR retenu : ${fmt(p.ibnr_retenu_total)} k$`,
      `- Chain-Ladder : ${fmt(p.ibnr_chain_ladder_total)} k$`,
      `- S/P attendu (Bornhuetter-Ferguson) : ${p.sp_attendu_bf == null ? '—' : `${fmt(p.sp_attendu_bf * 100, 1)} %`}`,
      `- CV Mack : ${p.cv_mack == null ? '—' : `${fmt(p.cv_mack * 100, 1)} %`}`,
      '',
      '| Année de survenance | Chain-Ladder (k$) | IBNR retenu (k$) | Deep Learning (k$) |',
      '|---:|---:|---:|---:|',
      ...yearly.map(row => `| ${row.year} | ${fmt(row.cl)} | ${fmt(row.retained)} | ${fmt(row.dl)} |`),
    )
  } else {
    lines.push('- Aucun résultat de provisionnement disponible.')
  }

  const dl = response?.deep_learning
  lines.push('', '## Comparaison Deep Learning')
  if (dl?.ibnr_dl_total != null) {
    lines.push(
      `- Estimation DL : ${fmt(dl.ibnr_dl_total)} k$`,
      `- Fourchette : ${fmt(dl.ibnr_dl_min)} – ${fmt(dl.ibnr_dl_max)} k$`,
      `- Écart vs Chain-Ladder : ${fmtPct(dl.ecart_vs_chain_ladder_pct)}`,
      `- Backtest : WAPE DL ${fmt(dl.backtest?.wape_reserve_dl_pct, 1)} % / WAPE CL ${fmt(dl.backtest?.wape_reserve_chain_ladder_pct, 1)} %`,
      `- Statut : ${dl.statut}`,
    )
  } else {
    lines.push('- Résultat Deep Learning non disponible pour cette analyse.')
  }

  const stress = response?.stress
  lines.push('', '## Scénario de stress')
  if (stress?.statut === 'ok') {
    lines.push(`- Scénario : ${stress.question}`)
    if (stress.provision) {
      lines.push(
        `- Provision : ${fmt(stress.provision.base)} → ${fmt(stress.provision.stress)} k$`,
        `- Variation : ${fmt(stress.provision.delta)} k$ (${fmtPct(stress.provision.delta_pct)})`,
      )
    }
    if (stress.best_estimate) {
      lines.push(`- Best Estimate : ${fmt(stress.best_estimate.base)} → ${fmt(stress.best_estimate.stress)} k$ (${fmtPct(stress.best_estimate.delta_pct)})`)
    }
    if (stress.fonds_propres_simplifies) {
      lines.push(`- Fonds propres simplifiés : ${fmt(stress.fonds_propres_simplifies.base)} → ${fmt(stress.fonds_propres_simplifies.stress)} k$ (${fmtPct(stress.fonds_propres_simplifies.delta_pct)})`)
    }
  } else {
    lines.push('- Aucun scénario de stress disponible pour cet assureur.')
  }

  const alerts = [
    ...(p?.alertes ?? []),
    ...(dl?.alertes ?? []),
    ...(stress?.alertes ?? []),
  ]
  lines.push('', '## Alertes et réserves')
  lines.push(...(alerts.length ? alerts.map(alert => `- ${alert}`) : ['- Aucune alerte remontée par les agents.']))
  lines.push('', '> Aide à la décision soumise à validation actuarielle. Les estimations de Deep Learning et de stress sont des analyses complémentaires, et ne remplacent pas le jugement actuariel.')
  return lines.join('\n')
}

export function ReportTab() {
  const { messages, lastResponse } = useStore()
  const [copied, setCopied] = useState(false)
  const responses = useMemo(() => {
    const fromMessages = messages
      .filter(message => message.role === 'assistant' && message.response)
      .map(message => message.response!)
    return lastResponse ? [...fromMessages, lastResponse] : fromMessages
  }, [messages, lastResponse])

  const quality = [...responses].reverse().find(response => response.qualite)?.qualite ?? null
  const companyCode = quality?.grcode ?? null
  const sameCompany = (response: OrchResponse) => {
    const responseCode = response.qualite?.grcode ?? response.deep_learning?.cible?.grcode
    return companyCode == null || responseCode == null || responseCode === companyCode
  }
  const forCompany = responses.filter(sameCompany)
  const provisionResponse = [...forCompany].reverse().find(response => response.provisionnement)
  const dlResponse = [...forCompany].reverse().find(response => response.deep_learning)
  const stressResponse = [...forCompany].reverse().find(response => response.stress)
  const validationResponse = [...forCompany].reverse().find(response => response.validation)
  const latestResponse = [...forCompany].reverse()[0] ?? null
  const reportResponse: OrchResponse | null = latestResponse ? {
    ...latestResponse,
    qualite: quality ?? latestResponse.qualite,
    provisionnement: provisionResponse?.provisionnement ?? null,
    deep_learning: dlResponse?.deep_learning ?? null,
    stress: stressResponse?.stress ?? null,
    validation: validationResponse?.validation ?? latestResponse.validation,
  } : null
  const provision = reportResponse?.provisionnement
  const dl = reportResponse?.deep_learning
  const stress = reportResponse?.stress
  const insurer = quality?.assureur || dl?.cible?.assureur || (companyCode ? `GRCODE ${companyCode}` : 'Non renseigné')
  const question = [...forCompany].reverse().find(response =>
    response.provisionnement || response.deep_learning || response.stress
  )?.question ?? ''

  const yearly = useMemo(() => {
    const rows = new Map<number, { year: number; cl: number | null; retained: number | null; dl: number | null }>()
    for (const decision of provision?.decisions ?? []) {
      rows.set(decision.annee_survenance, {
        year: decision.annee_survenance,
        cl: decision.ibnr_chain_ladder,
        retained: decision.ibnr,
        dl: null,
      })
    }
    for (const decision of dl?.decisions ?? []) {
      const current = rows.get(decision.annee) ?? { year: decision.annee, cl: null, retained: null, dl: null }
      rows.set(decision.annee, {
        ...current,
        cl: current.cl ?? decision.ibnr_cl,
        dl: decision.ibnr_dl,
      })
    }
    return [...rows.values()].sort((a, b) => a.year - b.year)
  }, [provision, dl])

  const markdown = markdownReport(insurer, quality?.annee_evaluation, question, reportResponse, yearly)
  const hasReport = Boolean(quality || provision || dl || stress)

  const copyMarkdown = async () => {
    await navigator.clipboard.writeText(markdown)
    setCopied(true)
    window.setTimeout(() => setCopied(false), 1800)
  }

  const exportPdf = () => {
    document.body.classList.add('printing-report')
    window.addEventListener('afterprint', () => document.body.classList.remove('printing-report'), { once: true })
    window.print()
  }

  if (!hasReport) {
    return (
      <div className="flex flex-col items-center justify-center h-full gap-3 px-6 text-center text-gray-400">
        <div className="text-4xl">📋</div>
        <p className="text-sm">Le rapport apparaîtra après une analyse d’assureur.</p>
        <p className="text-xs">Lancez un provisionnement, puis demandez si besoin une comparaison Deep Learning ou un scénario de stress.</p>
      </div>
    )
  }

  const comparisonData = [
    provision && { method: 'Chain-Ladder', ibnr: provision.ibnr_chain_ladder_total },
    provision && { method: 'Retenu (CL/BF)', ibnr: provision.ibnr_retenu_total },
    dl?.ibnr_dl_total != null && { method: 'Deep Learning', ibnr: dl.ibnr_dl_total },
  ].filter((row): row is { method: string; ibnr: number } => Boolean(row))
  const stressData = stress?.statut === 'ok' && stress.provision ? [
    { name: 'Provision', Base: stress.provision.base, Stressée: stress.provision.stress },
  ] : []
  const stressMetrics = [
    { label: 'Provision', values: stress?.provision },
    { label: 'Best Estimate', values: stress?.best_estimate },
    { label: 'Fonds propres simplifiés', values: stress?.fonds_propres_simplifies },
  ].filter((metric): metric is {
    label: string
    values: { base: number; stress: number; delta: number; delta_pct: number } 
  } => metric.values !== null && metric.values !== undefined)
  const allAlerts = [...(provision?.alertes ?? []), ...(dl?.alertes ?? []), ...(stress?.alertes ?? [])]

  return (
    <div className="report-scroll h-full overflow-auto p-4">
      <article className="print-report mx-auto max-w-5xl space-y-5 text-gray-800 dark:text-gray-100">
        <header className="flex flex-wrap items-start justify-between gap-3 border-b pb-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-widest text-accent-600">Copilote actuariel</p>
            <h1 className="mt-1 text-2xl font-bold">Rapport d’analyse actuarielle</h1>
            <p className="mt-1 text-sm text-gray-500">
              Généré le {new Date().toLocaleString('fr-FR')} · {question || 'Analyse consolidée'}
            </p>
          </div>
          <div className="no-print flex gap-2">
            <button onClick={copyMarkdown} className="flex items-center gap-1.5 rounded-xl border px-3 py-2 text-sm hover:bg-gray-50 dark:hover:bg-gray-700">
              {copied ? <Check size={14} /> : <Copy size={14} />}
              {copied ? 'Copié' : 'Copier Markdown'}
            </button>
            <button onClick={exportPdf} className="flex items-center gap-1.5 rounded-xl bg-accent-500 px-3 py-2 text-sm text-white hover:bg-accent-600">
              <Download size={14} /> Exporter PDF
            </button>
          </div>
        </header>

        <section className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <div className="report-card rounded-xl border bg-white p-3 dark:bg-gray-800">
            <div className="text-xs text-gray-400">Assureur</div>
            <div className="mt-1 font-semibold">{insurer}</div>
            {companyCode != null && <div className="text-xs text-gray-500">GRCODE {companyCode}</div>}
          </div>
          <div className="report-card rounded-xl border bg-white p-3 dark:bg-gray-800">
            <div className="text-xs text-gray-400">Année d’évaluation</div>
            <div className="mt-1 font-semibold">{quality?.annee_evaluation ?? '—'}</div>
          </div>
          <div className="report-card rounded-xl border bg-white p-3 dark:bg-gray-800">
            <div className="text-xs text-gray-400">Qualité des données</div>
            <div className="mt-1 font-semibold">{quality?.statut ?? 'Non évaluée'}</div>
            {quality && <div className="text-xs text-gray-500">{quality.nb_corrections} correction(s) · {quality.nb_facteurs_exclus} facteur(s) exclus</div>}
          </div>
          <div className="report-card rounded-xl border bg-white p-3 dark:bg-gray-800">
            <div className="text-xs text-gray-400">Verdict de validation</div>
            <div className="mt-1 font-semibold">{reportResponse?.validation?.verdict ?? 'Non évalué'}</div>
          </div>
        </section>

        <section className="report-card space-y-3">
          <div>
            <h2 className="text-lg font-semibold">Provisionnement et comparaison des méthodes</h2>
            <p className="text-xs text-gray-500">Montants en milliers de dollars (k$), selon l’unité des agents.</p>
          </div>
          {provision ? (
            <>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                {[
                  ['IBNR retenu', `${fmt(provision.ibnr_retenu_total)} k$`],
                  ['IBNR Chain-Ladder', `${fmt(provision.ibnr_chain_ladder_total)} k$`],
                  ['S/P attendu (BF)', provision.sp_attendu_bf == null ? '—' : `${fmt(provision.sp_attendu_bf * 100, 1)} %`],
                  ['CV Mack', provision.cv_mack == null ? '—' : `${fmt(provision.cv_mack * 100, 1)} %`],
                ].map(([label, value]) => (
                  <div key={label} className="rounded-xl border bg-white p-3 dark:bg-gray-800">
                    <div className="text-xs text-gray-400">{label}</div>
                    <div className="mt-1 font-mono font-semibold">{value}</div>
                  </div>
                ))}
              </div>
              {comparisonData.length > 0 && (
                <div className="rounded-xl border bg-white p-3 dark:bg-gray-800">
                  <h3 className="mb-2 text-sm font-medium">IBNR total par méthode</h3>
                  <ResponsiveContainer width="100%" height={240}>
                    <BarChart data={comparisonData} margin={{ top: 8, right: 20, bottom: 8, left: 12 }}>
                      <CartesianGrid strokeDasharray="3 3" />
                      <XAxis dataKey="method" tick={{ fontSize: 11 }} />
                      <YAxis tick={{ fontSize: 11 }} />
                      <Tooltip formatter={(value: number) => `${fmt(value)} k$`} />
                      <Bar dataKey="ibnr" name="IBNR (k$)" fill="#6D5CE8" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
              {yearly.length > 0 && (
                <div className="rounded-xl border bg-white p-3 dark:bg-gray-800">
                  <h3 className="mb-2 text-sm font-medium">IBNR par année de survenance</h3>
                  <ResponsiveContainer width="100%" height={260}>
                    <BarChart data={yearly} margin={{ top: 8, right: 20, bottom: 8, left: 12 }}>
                      <CartesianGrid strokeDasharray="3 3" />
                      <XAxis dataKey="year" tick={{ fontSize: 11 }} />
                      <YAxis tick={{ fontSize: 11 }} />
                      <Tooltip formatter={(value: number) => `${fmt(value)} k$`} />
                      <Legend />
                      <Bar dataKey="cl" name="Chain-Ladder" fill="#2563EB" />
                      <Bar dataKey="retained" name="Retenu (CL/BF)" fill="#7C3AED" />
                      <Bar dataKey="dl" name="Deep Learning" fill="#DC2626" />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </>
          ) : (
            <p className="rounded-xl border bg-gray-50 p-4 text-sm text-gray-500 dark:bg-gray-800">
              Aucun résultat de provisionnement disponible. Lancez une analyse IBNR pour compléter cette section.
            </p>
          )}
        </section>

        <section className="report-card space-y-3">
          <h2 className="text-lg font-semibold">Comparaison Deep Learning</h2>
          {dl?.ibnr_dl_total != null ? (
            <>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                {[
                  ['IBNR DL', `${fmt(dl.ibnr_dl_total)} k$`],
                  ['Fourchette', `${fmt(dl.ibnr_dl_min)} – ${fmt(dl.ibnr_dl_max)} k$`],
                  ['Écart vs Chain-Ladder', fmtPct(dl.ecart_vs_chain_ladder_pct)],
                  ['Statut du modèle', dl.statut],
                ].map(([label, value]) => (
                  <div key={label} className="rounded-xl border bg-purple-50 p-3 dark:bg-purple-900/20">
                    <div className="text-xs text-gray-500">{label}</div>
                    <div className="mt-1 font-mono font-semibold">{value}</div>
                  </div>
                ))}
              </div>
              {dl.backtest && (
                <p className="rounded-xl border p-3 text-sm">
                  Backtest sur {dl.backtest.assureurs_test} assureur(s) : WAPE Deep Learning {fmt(dl.backtest.wape_reserve_dl_pct, 1)} %,
                  contre {fmt(dl.backtest.wape_reserve_chain_ladder_pct, 1)} % pour Chain-Ladder ;
                  gain DL {fmtPct(dl.backtest.gain_dl_vs_chain_ladder_pct)} et taux de victoire {fmt(dl.backtest.taux_victoire_dl_pct, 1)} %.
                </p>
              )}
            </>
          ) : (
            <p className="rounded-xl border bg-gray-50 p-4 text-sm text-gray-500 dark:bg-gray-800">
              Résultat Deep Learning absent. Demandez une comparaison Deep Learning pour l’ajouter au rapport.
            </p>
          )}
        </section>

        <section className="report-card space-y-3">
          <h2 className="text-lg font-semibold">Scénario de stress</h2>
          {stress?.statut === 'ok' ? (
            <>
              <div className="rounded-xl border bg-orange-50 p-3 dark:bg-orange-900/20">
                <div className="text-xs font-semibold uppercase tracking-wide text-orange-700 dark:text-orange-300">Scénario appliqué</div>
                <div className="mt-1 font-medium">{stress.question}</div>
              </div>
              {stressData.length > 0 && (
                <div className="rounded-xl border bg-white p-3 dark:bg-gray-800">
                  <h3 className="mb-2 text-sm font-medium">Impact du stress sur la provision</h3>
                  <ResponsiveContainer width="100%" height={220}>
                    <BarChart data={stressData} margin={{ top: 8, right: 20, bottom: 8, left: 12 }}>
                      <CartesianGrid strokeDasharray="3 3" />
                      <XAxis dataKey="name" />
                      <YAxis />
                      <Tooltip formatter={(value: number) => `${fmt(value)} k$`} />
                      <Legend />
                      <Bar dataKey="Base" fill="#2563EB" />
                      <Bar dataKey="Stressée" fill="#F97316" />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                {stressMetrics.map(({ label, values }) => (
                  <div key={label} className="rounded-xl border bg-white p-3 dark:bg-gray-800">
                    <div className="text-xs text-gray-400">{label}</div>
                    <div className="mt-1 font-mono text-sm">
                      {fmt(values.base)} → {fmt(values.stress)} k$
                    </div>
                    <div className="text-xs text-gray-500">
                      Variation : {fmt(values.delta)} k$ ({fmtPct(values.delta_pct)})
                    </div>
                  </div>
                ))}
              </div>
            </>
          ) : (
            <p className="rounded-xl border bg-gray-50 p-4 text-sm text-gray-500 dark:bg-gray-800">
              Aucun scénario de stress disponible. Demandez un scénario (par exemple une hausse d’inflation) pour compléter cette comparaison.
            </p>
          )}
        </section>

        {allAlerts.length > 0 && (
          <section className="report-card rounded-xl border border-orange-200 bg-orange-50 p-4 dark:bg-orange-900/20">
            <h2 className="mb-2 font-semibold text-orange-800 dark:text-orange-200">Alertes et réserves</h2>
            <ul className="list-disc space-y-1 pl-5 text-sm text-orange-800 dark:text-orange-200">
              {allAlerts.map((alert, index) => <li key={`${index}-${alert}`}>{alert}</li>)}
            </ul>
          </section>
        )}

        {reportResponse?.validation?.controles && reportResponse.validation.controles.length > 0 && (
          <section className="report-card space-y-2">
            <h2 className="text-lg font-semibold">Contrôles de validation</h2>
            <div className="overflow-auto rounded-xl border">
              <table className="w-full text-sm">
                <thead className="bg-gray-50 dark:bg-gray-800">
                  <tr><th className="p-2 text-left">Contrôle</th><th className="p-2 text-left">Résultat</th><th className="p-2 text-left">Détail</th></tr>
                </thead>
                <tbody>
                  {reportResponse.validation.controles.map((control, index) => (
                    <tr key={index} className="border-t">
                      <td className="p-2">{control.controle}</td>
                      <td className="p-2 font-medium">{control.resultat}</td>
                      <td className="p-2 text-gray-500">{control.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}

        <footer className="border-t pt-3 text-xs leading-relaxed text-gray-500">
          Rapport d’aide à la décision. Les résultats, le scénario de stress et l’estimation Deep Learning doivent être revus et validés par un actuaire. Les sections sans données sont signalées comme non disponibles.
        </footer>
      </article>
    </div>
  )
}
