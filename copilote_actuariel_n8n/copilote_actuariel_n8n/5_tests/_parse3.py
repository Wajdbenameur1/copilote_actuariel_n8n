import json, os

def affiche(path, titre):
    print(f"\n{'='*60}\n  {titre}\n{'='*60}")
    try:
        o = json.load(open(path, encoding='utf-8'))
    except Exception as e:
        print("Erreur JSON:", e); return

    orch   = o.get('orchestrateur') or o
    statut = o.get('statut') or orch.get('statut')
    actifs = orch.get('agents_actives') or {}
    q = orch.get('qualite') or {}
    p = orch.get('provisionnement') or {}
    s = orch.get('stress') or {}
    r = orch.get('rag') or {}
    v = orch.get('validation') or {}
    rapport = o.get('rapport_markdown') or orch.get('rapport') or ''

    print(f"Statut      : {statut}")
    print(f"Agents      : {[k for k,v2 in actifs.items() if v2]}")
    if q: print(f"Qualite     : {q.get('statut')} | corrections={q.get('nb_corrections')}")
    if p and p.get('ibnr_retenu_total'):
        print(f"IBNR retenu : {p['ibnr_retenu_total']:,.0f}  (CL={p.get('ibnr_chain_ladder_total',0):,.0f})")
    if s: print(f"Stress      : {s.get('statut')}")
    if s.get('statut') == 'ok':
        prov = s.get('provision', {})
        print(f"  Base={prov.get('base',0):,.0f} -> Stresse={prov.get('stress',0):,.0f}  Delta={prov.get('delta',0):+,.0f} ({prov.get('delta_pct',0):+.1f}%)")
    if r: print(f"RAG         : {r.get('statut')} | {r.get('nb_passages',0)} passage(s)")
    for p2 in r.get('passages', []):
        print(f"  [{p2['source']}] {p2['passage'][:80]}...")
    if v: print(f"Validation  : {v.get('verdict')}")
    if rapport:
        print(f"\n--- Rapport (extrait 400 car.) ---\n{rapport[:400]}")

affiche('5_tests/_t1.json', 'Test 1 — STRESS avec fichier')
affiche('5_tests/_t2.json', 'Test 2 — RAG reglementaire (sans fichier)')
affiche('5_tests/_t3.json', 'Test 3 — Provisionnement seul (sans question)')
