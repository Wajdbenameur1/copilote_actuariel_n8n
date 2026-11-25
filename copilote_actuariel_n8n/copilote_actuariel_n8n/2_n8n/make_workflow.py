import json, os
API = os.environ.get("COPILOTE_API_URL", "http://localhost:8000")   # natif ; Docker : exporter COPILOTE_API_URL=http://host.docker.internal:8000
NEVER = {"response": {"response": {"neverError": True}}, "timeout": 300000}

# ── Code n8n : assemble un rapport Markdown à partir de la réponse de l'orchestrateur
# L'orchestrateur renvoie déjà un champ "rapport" (texte) + la structure complète
# (qualite, provisionnement, stress, rag, validation, trace). On enrichit le Markdown
# en utilisant la structure, et on conserve le rapport texte comme section de synthèse.
CODE = r"""// Rapport unifié à partir de la sortie de l'orchestrateur (/orchestrer)
const o = $input.first().json;                       // réponse de l'orchestrateur
const q = o.qualite || {};
const p = o.provisionnement || {};
const s = o.stress || {};
const dl = o.deep_learning || {};
const rag = o.rag || {};
const val = o.validation || {};
const actifs = o.agents_actives || {};

const n  = x => (x === null || x === undefined) ? 'n/a' : Math.round(x).toLocaleString('fr-FR');
const pc = x => (x === null || x === undefined) ? 'n/a' : (x >= 0 ? '+' : '') + x.toFixed(1) + ' %';

let md = `# Rapport — Copilote actuariel\\n\\n`;
md += `**Question** : ${o.question || '(sans question)'}\\n`;
md += `**Agents activés** : ${Object.keys(actifs).filter(k => actifs[k]).join(', ') || 'aucun'}\\n`;
md += `**Verdict validation** : ${val.verdict || o.statut || 'n/a'}\\n\\n`;

// 1. Qualité
if (q.statut) {
  md += `## 1. Qualité des données — statut ${q.statut}\\n`;
  md += `${q.nb_corrections ?? 0} correction(s) appliquée(s)`;
  if (q.politique) md += ` (politique : ${JSON.stringify(q.politique)})`;
  md += `.\\n`;
  for (const j of (q.journal || []).slice(0, 15))
    md += `- AY ${j.survenance} / retard ${j.retard} : ${j.regle} (${n(j.avant)} → ${n(j.apres)})\\n`;
  if (q.statut === 'BLOQUANT') md += `\\n> ⛔ ${q.raison || 'Données bloquantes'}\\n`;
}

// 2. Provisionnement
if (p.statut) {
  md += `\\n## 2. Provisionnement — statut ${p.statut}\\n`;
  if (p.ibnr_retenu_total !== undefined && p.ibnr_retenu_total !== null) {
    md += `- IBNR retenu : **${n(p.ibnr_retenu_total)}** (Chain-Ladder seul : ${n(p.ibnr_chain_ladder_total)})\\n`;
    if (p.sp_attendu_bf != null) md += `- S/P attendu utilisé pour BF : ${(p.sp_attendu_bf * 100).toFixed(1)} %\\n`;
    if (p.cv_mack != null) md += `- Incertitude Mack : CV = ${(p.cv_mack * 100).toFixed(1)} %\\n`;
    for (const d of (p.decisions || []).slice(0, 10))
      md += `  - AY ${d.annee_survenance} : ${d.methode} — IBNR ${n(d.ibnr)} (${d.raison})\\n`;
    for (const a of (p.alertes || [])) md += `- ⚠ ${typeof a === 'string' ? a : JSON.stringify(a)}\\n`;
  } else md += `Indisponible : ${JSON.stringify(p.detail || p.message || p)}\\n`;
}

// 3. Scénario & stress
if (s.statut) {
  md += `\\n## 3. Scénario & stress — statut ${s.statut}\\n`;
  if (s.statut === 'ok') {
    md += `Question : « ${s.question} »\\n\\n${s.resume_texte || ''}\\n`;
    if (s.provision) {
      md += `- Base : ${n(s.provision.base)} → Stressé : ${n(s.provision.stress)} (Δ ${n(s.provision.delta)}, ${pc(s.provision.delta_pct)})\\n`;
    }
    if (s.lien_provisionnement) {
      const l = s.lien_provisionnement;
      md += `\\n**Lien avec le provisionnement** : IBNR retenu ${n(l.ibnr_retenu_provisionnement)} → ` +
            `≈ ${n(l.ibnr_retenu_stresse_approx)} après stress (Δ ${n(l.delta_applique)}). ` +
            `Écart de cohérence Chain-Ladder Stress vs Provisionnement : ${pc(l.ecart_coherence_pct)}.\\n`;
    }
    for (const a of (s.alertes || [])) md += `- ⚠ ${typeof a === 'string' ? a : JSON.stringify(a)}\\n`;
  } else md += `${s.message || JSON.stringify(s)}\\n`;
}

// 3b. Deep Learning (estimation alternative)
if (dl.statut) {
  md += `\\n## 3b. Deep Learning — statut ${dl.statut}\\n`;
  if (dl.statut === 'ok' || dl.statut === 'indicatif') {
    const bt = dl.backtest || {};
    md += `- IBNR DL : **${n(dl.ibnr_dl_total)}** (fourchette ${n(dl.ibnr_dl_min)} – ${n(dl.ibnr_dl_max)})\\n`;
    md += `- Écart vs Chain-Ladder : ${pc(dl.ecart_vs_chain_ladder_pct)}\\n`;
    if (dl.ibnr_provisionnement_retenu != null)
      md += `- IBNR retenu Provisionnement : ${n(dl.ibnr_provisionnement_retenu)}\\n`;
    md += `- Backtest (${bt.assureurs_test || 'n/a'} assureurs) : WAPE CL=${(bt.wape_reserve_chain_ladder_pct||0).toFixed(1)} % / DL=${(bt.wape_reserve_dl_pct||0).toFixed(1)} % — gain ${pc(bt.gain_dl_vs_chain_ladder_pct)} — victoire ${(bt.taux_victoire_dl_pct||0).toFixed(0)} %\\n`;
    if (dl.statut === 'indicatif') md += `> ⚠ Statut indicatif : DL à utiliser comme contrôle de cohérence uniquement.\\n`;
    for (const a of (dl.alertes || [])) md += `- ⚠ ${typeof a === 'string' ? a : JSON.stringify(a)}\\n`;
    if (dl.explication) md += `\\n*${dl.explication}*\\n`;
  } else if (dl.statut === 'refuse') {
    const raison = (dl.alertes || ['refus sans détail'])[0];
    md += `> ⛔ Agent refusé — ${raison}\\n`;
  } else md += `${dl.message || JSON.stringify(dl)}\\n`;
}

// 4. RAG réglementaire
if (rag.statut || rag.status) {
  const ragStatus = rag.status || rag.statut;
  const ragSources = rag.sources || rag.passages || [];
  const citeesIdx  = rag.sources_citees || [];
  // Sources à afficher : citées par le LLM, ou les 3 premières si pas de LLM
  const sourcesAAfficher = citeesIdx.length > 0
    ? citeesIdx.map(i => ragSources[i-1]).filter(Boolean)
    : ragSources.slice(0, 3);

  md += `\\n## 4. RAG réglementaire — statut ${ragStatus} (mode: ${rag.mode || 'stub'})\\n`;
  if (ragStatus === 'ok') {
    // Réponse rédigée (si LLM disponible)
    if (rag.result) {
      md += `\\n**Réponse** : ${rag.result}\\n`;
    }
    // Sources citées uniquement
    if (sourcesAAfficher.length > 0) {
      md += `\\n**Sources citées** :\\n`;
      for (const [i, s] of sourcesAAfficher.entries())
        md += `- [${i+1}] ${s.corpus} Art.${s.article} — ${(s.titre_article||'').slice(0,60)}\\n`;
    }
    // Warnings
    for (const w of (rag.warnings||[])) md += `> ⚠ ${w}\\n`;
  } else if (ragStatus === 'no_source') {
    md += `> pas de source — question hors domaine réglementaire.\\n`;
  } else md += `${rag.message || rag.result || ''}\\n`;
}

// 5. Validation
md += `\\n## 5. Validation — verdict ${val.verdict || 'n/a'}\\n`;
for (const c of (val.controles || []))
  md += `- ${c.resultat} — ${c.controle} : ${c.detail}\\n`;

// Trace
md += `\\n## Trace d'exécution\\n`;
for (const t of (o.trace || [])) md += `- ${t}\\n`;

md += `\\n---\\n*Aide à la décision : résultats soumis à validation actuarielle. Les calculs sont déterministes (aucun chiffre généré par un LLM).*`;

// Code HTTP : 422 si bloquant/non valide, 200 sinon
const code = (o.statut === 'BLOQUANT' || o.statut === 'NON_VALIDE' || o.statut === 'erreur') ? 422 : 200;
return [{ json: { statut: o.statut, code_http: code, rapport_markdown: md, orchestrateur: o } }];
"""

CODE_ORCHESTRER = ""  # non utilisé

# Code JS qui appelle /orchestrer avec ou sans fichier selon ce que le webhook a reçu
CODE_ROUTE = r"""
// Appelle POST /orchestrer.
// Si un fichier binaire "data" est présent dans l'item → multipart avec file.
// Sinon → multipart sans file (RAG, question seule).
// Les deux cas utilisent le même endpoint ; FastAPI gère le fichier comme optionnel.

const BASE = 'http://127.0.0.1:8000';
const question   = $json.body?.question   || '';
const grcode     = $json.body?.grcode     || '';
const corpusPath = $json.body?.corpus_path || '';

// Construire le FormData
const form = new FormData();
form.append('question', question);
if (grcode)     form.append('grcode',      grcode);
if (corpusPath) form.append('corpus_path', corpusPath);

if ($binary?.data) {
  // Fichier présent : ajouter le binaire
  const buf  = Buffer.from($binary.data.data, 'base64');
  const blob = new Blob([buf], { type: $binary.data.mimeType || 'text/csv' });
  form.append('file', blob, $binary.data.fileName || 'data.csv');
}

const resp = await $http.request({
  method:  'POST',
  url:     `${BASE}/orchestrer`,
  body:    form,
  timeout: 300000,
});

return [{ json: resp }];
"""

nodes = [
 # 1) Webhook — reçoit optionnellement un fichier binaire "data" + question + grcode
 {"parameters": {"httpMethod": "POST", "path": "copilote-actuariel",
   "responseMode": "responseNode", "options": {}},
  "id": "webhook", "name": "Webhook", "type": "n8n-nodes-base.webhook",
  "typeVersion": 2, "position": [0, 300],
  "webhookId": "copilote-actuariel"},

 # 2) Code : appelle /orchestrer avec ou sans fichier (même endpoint, fichier optionnel)
 {"parameters": {"jsCode": CODE_ROUTE},
  "id": "orchestrateur", "name": "Orchestrateur", "type": "n8n-nodes-base.code",
  "typeVersion": 2, "position": [260, 300]},
 # 3) Assemblage du rapport Markdown
 {"parameters": {"jsCode": CODE}, "id": "assemblage", "name": "Assembler le rapport",
  "type": "n8n-nodes-base.code", "typeVersion": 2, "position": [520, 300]},

 # 4) Réponse finale
 {"parameters": {"respondWith": "json", "responseBody": "={{ JSON.stringify($json) }}",
   "options": {"responseCode": 200}},
  "id": "reponse", "name": "Réponse finale", "type": "n8n-nodes-base.respondToWebhook",
  "typeVersion": 1.1, "position": [780, 300]},
]
conn = {
 "Webhook":              {"main": [[{"node": "Orchestrateur",        "type": "main", "index": 0}]]},
 "Orchestrateur":        {"main": [[{"node": "Assembler le rapport", "type": "main", "index": 0}]]},
 "Assembler le rapport": {"main": [[{"node": "Réponse finale",       "type": "main", "index": 0}]]},
}
wf = {"name": "Copilote actuariel – Orchestrateur (Qualité → Provisionnement → Stress → RAG)",
      "nodes": nodes, "connections": conn, "settings": {"executionOrder": "v1"}, "active": True}
_SORTIE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "workflow_n8n_copilote_actuariel.json")
json.dump(wf, open(_SORTIE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print("workflow écrit,", len(nodes), "nœuds (orchestrateur) →", _SORTIE)
