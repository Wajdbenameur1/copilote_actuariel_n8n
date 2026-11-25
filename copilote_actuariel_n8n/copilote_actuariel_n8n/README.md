# Copilote actuariel — intégration n8n (Qualité → Provisionnement → Stress)

## Contenu du zip
```
copilote_actuariel_n8n/
├── README.md
├── requirements.txt
├── 1_api/                      API FastAPI
│   ├── api_agents.py           /qualite  /provisionnement  /stress  /sante  (+ monte /orchestrer)
│   ├── orchestrateur.py        /orchestrer : point d'entrée unique (chaîne les 3 agents + RAG + validation)
│   ├── core/                   code extrait des notebooks Qualité et Stress (généré)
│   └── provisionnement_pkg/agents/   <- À REMPLIR avec vos fichiers (voir LISEZ_MOI.txt)
├── 2_n8n/
│   ├── workflow_n8n_copilote_actuariel.json   à importer dans n8n (1 seul appel /orchestrer)
│   └── make_workflow.py        régénère le workflow
├── 3_outils/build_modules.py   régénère core/ depuis les notebooks
├── 4_sources/                  notebooks et rapport d'origine
└── 5_tests/                    ppauto_test.csv (données synthétiques) + test_chaine.sh
```

## Principe

### Point d'entrée unique : l'orchestrateur (`/orchestrer`)
```
Webhook (fichier + grcode + question)
 └► Orchestrateur /orchestrer
        ├─ Routeur (langage naturel) → n'active QUE les agents nécessaires
        ├─ Qualité → Provisionnement → Stress   (si fichier)
        ├─ RAG réglementaire                       (si question Solvabilité II)
        └─ Validation (cohérence) + Reporting
     ► Rapport unifié + trace + verdict
```
- Orchestration sélective (rapport §5.3) : une question réglementaire sans fichier n'appelle QUE le RAG ;
  un stress avec fichier appelle Qualité + Provisionnement + Stress + Validation.
- Validation déterministe (rapport §4.1) : IBNR positif, écart retenu vs CL < 25 %, CV Mack < 15 %,
  cohérence Stress/Provisionnement. Verdict : `VALIDE` / `VALIDE_AVEC_RESERVES` / `NON_VALIDE` / `BLOQUANT`.
- RAG = stub local (corpus Solvabilité II) — à brancher sur Qdrant/Chroma. Anti-hallucination : si rien trouvé,
  il le signale sans inventer (rapport §7.5).
- Les questions clairement hors actuariat et assurance reçoivent une réponse indiquant le périmètre du copilote ;
  aucun agent n'est lancé, même si un fichier est encore sélectionné.

### Appel direct des agents (toujours possible, en granulaire)
```
 └► Agent Qualité ──(triangle nettoyé + primes)──► Agent Provisionnement
        └──────── triangle nettoyé ─────────────►└► Agent Stress ► Rapport
```
- Provisionnement utilise le triangle **nettoyé** par Qualité (plus de CSV propre).
- Stress reçoit le triangle nettoyé **et** la sortie du Provisionnement : il stresse la réserve retenue et alerte si
  son Chain-Ladder s'écarte de plus de 1 % de celui du Provisionnement.
- Si Qualité renvoie `BLOQUANT`, le workflow s'arrête (HTTP 422) avec la raison.

## Démarrage
1. Copier `provisionnement.py`, `agent_provisionnement.py`, `regles.py` dans `1_api/provisionnement_pkg/agents/`.
2. `pip install -r requirements.txt`
3. `cd 1_api && uvicorn api_agents:app --host 0.0.0.0 --port 8000` (test : http://localhost:8000/sante ou /orchestrer/sante)
4. Test sans n8n : `bash 5_tests/test_chaine.sh` (chaîne 3 agents) ou `bash 5_tests/test_chaine.sh orch` (orchestrateur)
5. n8n → *Import from file* → `2_n8n/workflow_n8n_copilote_actuariel.json`
6. Le workflow n'a plus qu'**un seul nœud HTTP** (`/orchestrer`) ; remplacer `http://host.docker.internal:8000` par votre URL :
   Docker → `host.docker.internal:8000` · sans Docker → `localhost:8000` · Colab → URL ngrok.
7. Activer le workflow :
```
curl -X POST http://localhost:5678/webhook/copilote-actuariel \
  -F "data=@votre_fichier.csv" -F "grcode=353" -F "question=inflation de 3 % à 5 %"
```
(éditeur n8n en test : `webhook-test` au lieu de `webhook`)

### Appel direct de l'orchestrateur (sans n8n)
```
curl -X POST http://localhost:8000/orchestrer \
  -F "file=@votre_fichier.csv" -F "grcode=353" -F "question=inflation de 3 % à 5 %"
```
Réponse : JSON unifié avec `statut` (verdict), `qualite`, `provisionnement`, `stress`, `rag`, `validation`,
`rapport` (synthèse texte) et `trace` (journal d'exécution). Question réglementaire sans fichier :
`curl -X POST http://localhost:8000/orchestrer -F "question=qu'est-ce que le best estimate"` → RAG seul.

## Si vous modifiez les notebooks
`cd 3_outils && python build_modules.py ../4_sources` génère `core/` dans le dossier courant : le copier dans `1_api/core/`.
`cd 2_n8n && python make_workflow.py` régénère le workflow.

## Choix à connaître
- Pas de dialogue `input()` : la POLITIQUE par défaut s'applique ; champ `politique` (JSON) pour la changer,
  ex. `{"negatifs":"valeur_absolue"}`. Toutes les corrections sont dans `journal`.
- LLM FLAN-T5 du Stress désactivé (routage par règles).
- Hypothèses financières du Stress (taux 3 %, actifs = 120 % du BE, obligations) = hypothèses de travail du notebook.
- Un choc de taux seul ne change pas la provision nominale (il agit sur le BE actualisé et les fonds propres).
- Réserve retenue stressée = approximation (choc Chain-Ladder ajouté à la réserve retenue).
