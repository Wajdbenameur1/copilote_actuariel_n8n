import json, sys

def affiche(path, titre):
    print(f"\n{'='*60}")
    print(f"  {titre}")
    print('='*60)
    try:
        o = json.load(open(path, encoding='utf-8'))
    except Exception as e:
        print("Erreur JSON :", e)
        print(open(path, encoding='utf-8', errors='replace').read()[:400])
        return

    # La reponse du noeud n8n "Assembler le rapport" encapsule dans orchestrateur
    orch = o.get('orchestrateur') or o
    statut  = o.get('statut') or orch.get('statut')
    rapport = o.get('rapport_markdown') or orch.get('rapport')
    actifs  = orch.get('agents_actives') or {}

    print(f"Statut      : {statut}")
    print(f"Agents      : {[k for k,v in actifs.items() if v]}")

    q = orch.get('qualite') or {}
    p = orch.get('provisionnement') or {}
    s = orch.get('stress') or {}
    r = orch.get('rag') or {}
    v = orch.get('validation') or {}

    if q: print(f"Qualite     : {q.get('statut')} | corrections = {q.get('nb_corrections')}")
    if p: print(f"IBNR retenu : {p.get('ibnr_retenu_total'):,.0f}" if p.get('ibnr_retenu_total') else "Provisionnement : (vide)")
    if s: print(f"Stress      : {s.get('statut')}")
    if r: print(f"RAG         : {r.get('statut')} | {r.get('nb_passages',0)} passage(s)")
    if v: print(f"Validation  : {v.get('verdict')}")

    if rapport:
        print("\n--- Rapport Markdown (extrait) ---")
        print(rapport[:800])

affiche('5_tests/_wh_stress.json', 'STRESS avec fichier  →  n8n /orchestrer')
affiche('5_tests/_wh_rag.json',    'RAG reglementaire   →  n8n /orchestrer')
