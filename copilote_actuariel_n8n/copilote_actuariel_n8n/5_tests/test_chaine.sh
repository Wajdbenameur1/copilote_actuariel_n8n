#!/bin/bash
# Teste la chaîne complète sans n8n (API lancée).
#   bash test_chaine.sh [grcode] [port]          → chaîne 3 agents (qualité → provisionnement → stress)
#   bash test_chaine.sh orch [grcode] [port]     → orchestrateur (appel unique /orchestrer)
#   bash test_chaine.sh rag [port]               → orchestrateur, question réglementaire sans fichier
cd "$(dirname "$0")"
MODE=${1:-chain}; shift 2>/dev/null
G=${1:-353}; PORT=${2:-8000}

if [ "$MODE" = "orch" ]; then
  echo "=== Orchestrateur (stress avec fichier) ==="
  curl -s -X POST localhost:$PORT/orchestrer \
    -F "file=@ppauto_test.csv" -F "grcode=$G" -F "question=inflation de 3 % à 5 %" \
    -o /tmp/orch.json
  PORT=$PORT python3 - <<'P'
import json
o=json.load(open("/tmp/orch.json"))
print("Verdict   :", o.get("statut"))
print("Agents    :", {k:v for k,v in o.get("agents_actives",{}).items() if v})
p=o.get("provisionnement",{}) or {}
s=o.get("stress",{}) or {}
if p: print("IBNR retenu:", p.get("ibnr_retenu_total"))
print("--- Rapport ---")
print(o.get("rapport","(vide)"))
P

elif [ "$MODE" = "rag" ]; then
  echo "=== Orchestrateur (RAG, sans fichier) ==="
  curl -s -X POST localhost:$PORT/orchestrer \
    -F "question=qu'est-ce que le best estimate et le risk margin" \
    -o /tmp/rag.json
  PORT=$PORT python3 - <<'P'
import json
o=json.load(open("/tmp/rag.json"))
print("Verdict   :", o.get("statut"))
rag=o.get("rag",{}) or {}
print("RAG       :", rag.get("statut"), "-", rag.get("nb_passages",0), "passage(s)")
for p in rag.get("passages",[]):
    print("  ["+p.get("source","")+"]", p.get("passage","")[:100])
P

else
  echo "=== Chaîne 3 agents ==="
  curl -s -F "file=@ppauto_test.csv" -F "grcode=$G" localhost:$PORT/qualite -o /tmp/q.json
  curl -s -H "Content-Type: application/json" -d @/tmp/q.json localhost:$PORT/provisionnement -o /tmp/p.json
  PORT=$PORT python3 - <<'P'
import json,subprocess,os
q=json.load(open("/tmp/q.json")); p=json.load(open("/tmp/p.json"))
print("Qualité :",q.get("statut"),q.get("nb_corrections"),"corrections")
print("Provisionnement :",p.get("statut"),p.get("ibnr_retenu_total"))
b=json.dumps({"question":"inflation de 3 % à 5 %","qualite":q,"provisionnement":p})
s=json.loads(subprocess.run(["curl","-s","-H","Content-Type: application/json","-d",b,"localhost:%s/stress"%os.environ["PORT"]],capture_output=True,text=True).stdout)
print(s.get("resume_texte",s))
P
fi
