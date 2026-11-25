"""
Endpoints « pour Claude orchestrateur » : l'état (triangle nettoyé, sorties des agents) reste côté serveur,
identifié par un run_id. Claude n'échange que des RÉSUMÉS courts -> peu de tokens, aucun chiffre recopié par le LLM.

    POST /run/upload              fichier + grcode (+politique)   -> run_id           (étape déterministe, hors LLM)
    POST /run/{id}/qualite                                         -> résumé qualité
    POST /run/{id}/provisionnement                                 -> résumé provisionnement   (exige qualité)
    POST /run/{id}/stress         {"question": "..."}              -> résumé scénario          (exige qualité + provisionnement)
L'ordre est imposé par l'API (HTTP 409 si une étape amont manque) : le LLM ne peut pas le contourner.
L'état est gardé en mémoire (perdu au redémarrage de l'API).
"""
import io, json, uuid
from typing import Any, Dict, Optional
from fastapi import APIRouter, UploadFile, File, Form, HTTPException
from fastapi.responses import JSONResponse
from starlette.datastructures import UploadFile as SUploadFile

router = APIRouter(prefix="/run", tags=["orchestrateur"])
RUNS: Dict[str, Dict[str, Any]] = {}


def _run(run_id: str) -> Dict[str, Any]:
    if run_id not in RUNS:
        raise HTTPException(404, detail={"statut": "erreur", "message": f"run_id inconnu : {run_id}"})
    return RUNS[run_id]


def _json(resp: JSONResponse) -> dict:
    return json.loads(resp.body)


@router.post("/upload")
async def upload(file: UploadFile = File(...), grcode: Optional[int] = Form(None), politique: Optional[str] = Form(None)):
    run_id = uuid.uuid4().hex[:12]
    RUNS[run_id] = {"bytes": await file.read(), "nom": file.filename or "donnees.csv",
                    "grcode": grcode, "politique": politique}
    return {"run_id": run_id, "fichier": RUNS[run_id]["nom"], "grcode": grcode}


@router.post("/{run_id}/qualite")
async def run_qualite(run_id: str):
    import api_agents as A
    r = _run(run_id)
    up = SUploadFile(file=io.BytesIO(r["bytes"]), filename=r["nom"])
    q = _json(await A.qualite(file=up, grcode=r["grcode"], politique=r["politique"]))
    r["qualite"] = q
    if q.get("statut") == "BLOQUANT":
        return {"statut": "BLOQUANT", "raison": q.get("raison"), "suite": "Arrêter : données inexploitables."}
    return {"statut": q["statut"], "grcode": q.get("grcode"), "annee_evaluation": q.get("annee_evaluation"),
            "nb_corrections": q.get("nb_corrections"), "nb_facteurs_exclus": q.get("nb_facteurs_exclus"),
            "politique": q.get("politique"),
            "journal": [{k: j.get(k) for k in ("triangle", "survenance", "retard", "avant", "apres", "regle")}
                        for j in (q.get("journal") or [])[:12]]}


@router.post("/{run_id}/provisionnement")
async def run_prov(run_id: str):
    import api_agents as A
    r = _run(run_id)
    q = r.get("qualite")
    if not q or q.get("statut") == "BLOQUANT":
        raise HTTPException(409, detail={"statut": "erreur", "message": "Appeler d'abord l'outil qualité (et il ne doit pas être BLOQUANT)."})
    p = _json(await A.provisionnement(q))
    r["prov"] = p
    return {k: p.get(k) for k in ("statut", "ibnr_retenu_total", "ibnr_chain_ladder_total", "sp_attendu_bf",
                                  "erreur_standard_mack", "cv_mack", "backtest_erreur_relative", "alertes")} | {
        "decisions": [{"annee": d["annee_survenance"], "methode": d["methode"], "pct_paye": round(d["pct_paye"], 3),
                       "ibnr": round(d["ibnr"])} for d in p.get("decisions", [])]}


@router.post("/{run_id}/stress")
async def run_stress(run_id: str, body: Dict[str, Any]):
    import api_agents as A
    r = _run(run_id)
    if "qualite" not in r or "prov" not in r:
        raise HTTPException(409, detail={"statut": "erreur", "message": "Appeler d'abord qualité PUIS provisionnement."})
    s = _json(await A.stress({"question": body.get("question", ""), "qualite": r["qualite"], "provisionnement": r["prov"]}))
    r.setdefault("stress", []).append(s)
    garde = ("agent", "question", "statut", "message", "erreurs", "hypotheses", "provision", "resume_texte",
             "alertes", "lien_provisionnement", "alertes_heritees")
    return {k: s[k] for k in garde if k in s}


@router.post("/{run_id}/validation")
async def run_validation(run_id: str):
    """Agent Validation (rapport §4.1) : contrôles DÉTERMINISTES de cohérence entre les agents. Pas de LLM ici."""
    r = _run(run_id)
    if "qualite" not in r or "prov" not in r:
        raise HTTPException(409, detail={"statut": "erreur", "message": "Appeler d'abord qualité PUIS provisionnement."})
    q, p, stress = r["qualite"], r["prov"], r.get("stress", [])
    controles = []

    def ctrl(nom, ok, detail, grave=False):
        controles.append({"controle": nom, "resultat": "OK" if ok else ("ECHEC" if grave else "RESERVE"), "detail": detail})

    nb_cell = max(len(q.get("triangle_long", [])), 1)
    part = q.get("nb_corrections", 0) / nb_cell
    ctrl("Qualité : part de cellules corrigées < 5 %", part < 0.05, f"{q.get('nb_corrections', 0)} corrections sur {nb_cell} cellules ({part:.1%})")
    ibr, ibcl = p.get("ibnr_retenu_total"), p.get("ibnr_chain_ladder_total")
    ctrl("Provisionnement : IBNR retenu positif", ibr is not None and ibr >= 0, f"IBNR retenu = {ibr}", grave=True)
    if ibr and ibcl:
        ecart = (ibr - ibcl) / ibcl
        ctrl("Provisionnement : écart retenu vs Chain-Ladder < 25 %", abs(ecart) < 0.25, f"écart {ecart:+.1%}")
    if p.get("cv_mack") is not None:
        ctrl("Incertitude : CV de Mack < 15 %", p["cv_mack"] < 0.15, f"CV = {p['cv_mack']:.1%}")
    if p.get("backtest_erreur_relative") is not None:
        ctrl("Backtest : erreur relative < 10 %", p["backtest_erreur_relative"] < 0.10, f"erreur = {p['backtest_erreur_relative']:.1%}")
    if p.get("sp_attendu_bf") is not None:
        ctrl("BF : S/P attendu plausible (30 %–120 %)", 0.3 <= p["sp_attendu_bf"] <= 1.2, f"S/P = {p['sp_attendu_bf']:.1%}")
    ctrl("Provisionnement : alertes de l'agent", not p.get("alertes"), "; ".join(p.get("alertes", [])) or "aucune")
    for s in stress:
        if s.get("statut") != "ok":
            continue
        lien = s.get("lien_provisionnement") or {}
        e = lien.get("ecart_coherence_pct")
        if e is not None:
            ctrl(f"Cohérence Stress/Provisionnement ({s.get('question', '')[:40]})", abs(e) <= 1.0, f"écart Chain-Ladder = {e:+.2f} %", grave=abs(e) > 5)
        if lien.get("ibnr_retenu_provisionnement") is not None and lien.get("delta_applique") is not None:
            attendu = lien["ibnr_retenu_provisionnement"] + lien["delta_applique"]
            ctrl("Stress : IBNR stressé = retenu + choc", abs(lien["ibnr_retenu_stresse_approx"] - attendu) < 1, "contrôle arithmétique")
    if not stress:
        controles.append({"controle": "Stress", "resultat": "NON_EVALUE", "detail": "aucun scénario exécuté"})
    verdict = ("NON_VALIDE" if any(c["resultat"] == "ECHEC" for c in controles)
               else "VALIDE_AVEC_RESERVES" if any(c["resultat"] == "RESERVE" for c in controles) else "VALIDE")
    r["validation"] = {"verdict": verdict, "controles": controles}
    return r["validation"]
