"""
API des 3 agents du Copilote actuariel, appelée par n8n (nœuds « HTTP Request »).

    POST /qualite           fichier (CSV/XLSX/PDF) + grcode  ->  triangle nettoyé + journal
    POST /provisionnement   sortie de /qualite               ->  IBNR retenu, décisions, alertes
    POST /stress            question + /qualite + /provisionnement -> scénario chiffré

Chaînage (cf. rapport §4 et §8.2) :
    Qualité ──► Provisionnement ──► Stress
       └────────────────────────────►┘      (Stress reçoit AUSSI le triangle nettoyé)

Lancer :  uvicorn api_agents:app --host 0.0.0.0 --port 8000
"""
import io, os, sys, json, math, tempfile
from typing import Optional, Any, Dict
from pathlib import Path

# Charger les variables d'environnement depuis .env (clé Groq, etc.)
_env_file = Path(__file__).parent / ".env"
if _env_file.exists():
    for _line in _env_file.read_text(encoding="utf-8").splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())
import numpy as np
import pandas as pd
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import JSONResponse, HTMLResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
# Dossier qui contient agents/ (provisionnement.py, agent_provisionnement.py, regles.py) : voir README
AGENTS_DIR = os.environ.get("AGENTS_DIR", os.path.join(HERE, "provisionnement_pkg"))
sys.path.insert(0, AGENTS_DIR)

from core import qualite_core as Q      # noqa: E402
from core import stress_core as S       # noqa: E402

app = FastAPI(title="Copilote actuariel - agents", version="1.0")

# CORS — autorise l'interface web (même machine, port différent ou fichier local)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Interface web
@app.get("/", response_class=HTMLResponse)
async def interface():
    """Sert l'interface web du Copilote Actuariel."""
    html_path = Path(__file__).parent / "interface.html"
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))

# Orchestrateur central — point d'entrée unique (rapport §4 / §8.2)
from orchestrateur import router as _orch_router  # noqa: E402
app.include_router(_orch_router)


# --------------------------------------------------------------------------- utilitaires
def clean(o: Any) -> Any:
    """Rend n'importe quelle structure (numpy/pandas/NaN) sérialisable en JSON valide (NaN -> null)."""
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        return None if (math.isnan(o) or math.isinf(o)) else float(o)
    if isinstance(o, np.ndarray):
        return clean(o.tolist())
    if isinstance(o, pd.DataFrame):
        return clean(o.reset_index().to_dict(orient="records"))
    if isinstance(o, pd.Series):
        return clean(o.to_dict())
    if isinstance(o, (pd.Timestamp,)):
        return str(o)
    return o


def erreur(code: int, agent: str, message: str):
    raise HTTPException(status_code=code, detail={"agent": agent, "statut": "erreur", "message": message})


def _nom_assureur(df: pd.DataFrame) -> Optional[str]:
    if "GRNAME" not in df.columns:
        return None
    noms = df["GRNAME"].dropna().astype(str).str.strip()
    return next((nom for nom in noms if nom), None)


# --------------------------------------------------------------------------- 1) QUALITÉ
@app.post("/qualite/step")
async def qualite_step(payload: Dict[str, Any]):
    """
    Traitement interactif Qualité — étape par étape.

    Flux :
      1. Premier appel : { file_b64, filename, grcode } → retourne la 1ère anomalie
      2. Appels suivants : { session_id, decisions: {id: choix} } → retourne la suivante ou le résultat final

    Retourne :
      { type: "anomalie", anomalie: {...}, nb_total, idx_courant, session_id }
      ou { type: "resultat", qualite: {...} } quand toutes les décisions sont prises
    """
    import base64, io as _io, json as _json

    # ── Première étape : upload du fichier ──────────────────────────────────
    if "file_b64" in payload:
        raw_b64  = payload["file_b64"]
        filename = payload.get("filename", "data.csv")
        grcode   = payload.get("grcode")

        try:
            file_bytes = base64.b64decode(raw_b64)
        except Exception as e:
            erreur(422, "Qualité", f"Fichier base64 invalide : {e}")

        suffixe = os.path.splitext(filename)[1].lower() or ".csv"
        with tempfile.NamedTemporaryFile(suffix=suffixe, delete=False) as tmp:
            tmp.write(file_bytes)
            chemin = tmp.name
        try:
            brut = Q.charger_fichier(chemin)
            Q.MODE_INTERACTIF = False
            d = Q.normaliser(brut.copy(), verbose=False, mode_interactif=False)
        except Exception as e:
            erreur(422, "Qualité", f"Fichier inexploitable : {e}")
        finally:
            os.unlink(chemin)

        if "GRCODE" in d.columns:
            codes = d["GRCODE"].dropna().unique()
            if grcode is None and len(codes) == 1:
                grcode = int(codes[0])
            elif grcode is None and len(codes) > 1:
                return JSONResponse({
                    "type": "choix_grcode",
                    "grcode_disponibles": [int(c) for c in sorted(codes)],
                    "message": f"Le fichier contient {len(codes)} assureurs. Choisissez un GRCODE.",
                    "file_b64": raw_b64, "filename": filename,
                })
            if grcode:
                d = d[d["GRCODE"] == int(grcode)].copy()

        # Détecter toutes les anomalies
        try:
            import numpy as _np
            annee_eval = int(d.AccidentYear.max())
            paye_brut  = Q.construire_triangle(d, "Paid", annee_eval)
            enc_brut   = Q.construire_triangle(d, "Incurred", annee_eval)
            obs        = Q.observe(paye_brut, annee_eval)
            anomalies  = _detecter_anomalies(paye_brut, enc_brut, obs)
        except Exception as e:
            erreur(500, "Qualité", f"Détection impossible : {e}")

        # Créer une session
        import uuid
        session_id = str(uuid.uuid4())[:8]
        _SESSIONS[session_id] = {
            "file_b64": raw_b64, "filename": filename,
            "grcode": grcode, "anomalies": anomalies, "decisions": {}
        }

        if not anomalies:
            # Aucune anomalie → lancer directement
            return await _finaliser_qualite(session_id, d, grcode)

        return JSONResponse(clean({
            "type": "anomalie",
            "session_id": session_id,
            "nb_total": len(anomalies),
            "idx_courant": 0,
            "anomalie": anomalies[0],
        }))

    # ── Étapes suivantes : enregistrer une décision ──────────────────────────
    session_id = payload.get("session_id")
    if not session_id or session_id not in _SESSIONS:
        erreur(422, "Qualité", "session_id invalide ou expiré.")

    sess = _SESSIONS[session_id]
    decision_id  = payload.get("decision_id")
    choix        = payload.get("choix")
    apply_all    = payload.get("apply_all", False)

    if decision_id and choix:
        sess["decisions"][decision_id] = choix
        if apply_all:
            # Trouver le type de cette anomalie et appliquer à toutes
            anomalie = next((a for a in sess["anomalies"] if a["id"] == decision_id), None)
            if anomalie:
                for a in sess["anomalies"]:
                    if a["type"] == anomalie["type"] and a["id"] not in sess["decisions"]:
                        sess["decisions"][a["id"]] = choix

    # Trouver la prochaine anomalie sans décision
    prochaine_idx = next(
        (i for i, a in enumerate(sess["anomalies"]) if a["id"] not in sess["decisions"]),
        None
    )

    if prochaine_idx is not None:
        return JSONResponse(clean({
            "type": "anomalie",
            "session_id": session_id,
            "nb_total": len(sess["anomalies"]),
            "idx_courant": prochaine_idx,
            "anomalie": sess["anomalies"][prochaine_idx],
        }))

    # Toutes les décisions prises → construire la politique et lancer /qualite
    politique = _decisions_vers_politique(sess["decisions"], sess["anomalies"])
    file_bytes = base64.b64decode(sess["file_b64"])
    filename   = sess["filename"]
    suffixe    = os.path.splitext(filename)[1].lower() or ".csv"

    with tempfile.NamedTemporaryFile(suffix=suffixe, delete=False) as tmp:
        tmp.write(file_bytes)
        chemin = tmp.name
    try:
        brut = Q.charger_fichier(chemin)
        d2   = Q.normaliser(brut.copy(), verbose=False, mode_interactif=False)
        if "GRCODE" in d2.columns and sess["grcode"]:
            d2 = d2[d2["GRCODE"] == int(sess["grcode"])].copy()
    finally:
        os.unlink(chemin)

    return await _finaliser_qualite(session_id, d2, sess["grcode"], politique)


_SESSIONS: Dict[str, Any] = {}


def _detecter_anomalies(paye_brut, enc_brut, obs) -> list:
    """Détecte toutes les anomalies et retourne une liste de dicts."""
    import numpy as _np
    anomalies = []

    DESC = {
        "facteur_pondere": "Valeur précédente × facteur pondéré Chain-Ladder",
        "interpolation": "Interpolation log-linéaire entre valeurs voisines",
        "facteur_median": "Valeur précédente × facteur médian",
        "valeur_precedente": "Report de la valeur du retard précédent",
        "mediane_colonne": "Médiane des autres survenances à ce retard",
        "moyenne_colonne": "Moyenne des autres survenances à ce retard",
        "rejeter": "⛔ Arrêter — renvoyer le fichier pour correction",
        "conserver": "Garder le facteur tel quel",
        "exclure": "Ignorer ce facteur dans le calcul de la colonne",
        "winsoriser": "Ramener le facteur à la borne robuste",
        "mediane": "Remplacer par la médiane du retard",
        "signaler": "Conserver et noter dans le journal",
        "plancher": "Remonter au niveau du retard précédent",
        "aligner": "Relever l'encouru au niveau du payé",
        "zero": "Remplacer par 0",
        "valeur_absolue": "Prendre la valeur absolue |x|",
    }

    # 1. Négatifs
    for nom_t, t in (("Paye", paye_brut), ("Encouru", enc_brut)):
        for i in range(t.shape[0]):
            for j in range(t.shape[1]):
                if obs.iloc[i, j] and _np.isfinite(float(t.iloc[i, j])) and float(t.iloc[i, j]) < 0:
                    anomalies.append({
                        "id": f"neg_{nom_t}_{i}_{j}",
                        "type": "negatifs",
                        "titre": "🔴 Valeur négative",
                        "triangle": nom_t,
                        "survenance": int(t.index[i]),
                        "retard": int(t.columns[j]),
                        "avant": float(t.iloc[i, j]),
                        "contexte": f"{nom_t} négatif : AY {t.index[i]}, retard {t.columns[j]} = {t.iloc[i, j]:,.0f}",
                        "explication": "Un cumul de sinistres ne peut pas être négatif. Causes : erreur de signe, recours mal comptabilisé.",
                        "choix_possibles": Q.CHOIX["negatifs"],
                        "descriptions": {c: DESC.get(c, c) for c in Q.CHOIX["negatifs"]},
                        "defaut": Q.POLITIQUE["negatifs"],
                    })

    # 2. Manquants
    for nom_t, t in (("Paye", paye_brut), ("Encouru", enc_brut)):
        for i in range(t.shape[0]):
            for j in range(t.shape[1]):
                v = t.iloc[i, j]
                if obs.iloc[i, j] and (v is None or (hasattr(v, '__float__') and _np.isnan(float(v)))):
                    anomalies.append({
                        "id": f"man_{nom_t}_{i}_{j}",
                        "type": "manquants",
                        "titre": "🟡 Valeur manquante",
                        "triangle": nom_t,
                        "survenance": int(t.index[i]),
                        "retard": int(t.columns[j]),
                        "avant": None,
                        "contexte": f"Valeur manquante dans {nom_t} : AY {t.index[i]}, retard {t.columns[j]}",
                        "explication": "Cette case devrait être observée mais est vide. Une valeur doit être imputée pour calculer les facteurs.",
                        "choix_possibles": Q.CHOIX["manquants"],
                        "descriptions": {c: DESC.get(c, c) for c in Q.CHOIX["manquants"]},
                        "defaut": Q.POLITIQUE["manquants"],
                    })

    # 3. Payé décroissant
    for i, ay in enumerate(paye_brut.index):
        for j in range(1, paye_brut.shape[1]):
            p0 = paye_brut.iloc[i, j-1]
            p1 = paye_brut.iloc[i, j]
            try:
                if obs.iloc[i, j] and _np.isfinite(float(p0)) and _np.isfinite(float(p1)) and float(p1) < float(p0):
                    pct = 100 * (float(p0) - float(p1)) / float(p0)
                    anomalies.append({
                        "id": f"dec_{i}_{j}",
                        "type": "paye_decroissant",
                        "titre": "🟠 Payé cumulé décroissant",
                        "triangle": "Paye",
                        "survenance": int(ay),
                        "retard": int(paye_brut.columns[j]),
                        "avant": float(p1),
                        "avant_precedent": float(p0),
                        "contexte": f"Payé décroissant : AY {ay}, retard {paye_brut.columns[j]} = {float(p1):,.0f} < {float(p0):,.0f} (retard {paye_brut.columns[j-1]}) − baisse de {pct:.1f}%",
                        "explication": "Un cumul de paiements ne peut que croître. Causes : remboursement, erreur de saisie, changement de périmètre.",
                        "choix_possibles": Q.CHOIX["paye_decroissant"],
                        "descriptions": {c: DESC.get(c, c) for c in Q.CHOIX["paye_decroissant"]},
                        "defaut": Q.POLITIQUE["paye_decroissant"],
                    })
            except Exception:
                pass

    # 4. Payé > Encouru
    for i, ay in enumerate(paye_brut.index):
        for j in range(paye_brut.shape[1]):
            try:
                p = float(paye_brut.iloc[i, j])
                e = float(enc_brut.iloc[i, j])
                if obs.iloc[i, j] and _np.isfinite(p) and _np.isfinite(e) and p > e * 1.0001:
                    anomalies.append({
                        "id": f"sup_{i}_{j}",
                        "type": "paye_sup_encouru",
                        "titre": "🟣 Payé > Encouru",
                        "triangle": "Paye/Encouru",
                        "survenance": int(ay),
                        "retard": int(paye_brut.columns[j]),
                        "avant": e,
                        "paye": p,
                        "contexte": f"Payé ({p:,.0f}) > Encouru ({e:,.0f}) : AY {ay}, retard {paye_brut.columns[j]}",
                        "explication": "L'encouru (payé + provisions) doit toujours être ≥ payé. Causes : provisions insuffisantes, erreur de saisie.",
                        "choix_possibles": Q.CHOIX["paye_sup_encouru"],
                        "descriptions": {c: DESC.get(c, c) for c in Q.CHOIX["paye_sup_encouru"]},
                        "defaut": Q.POLITIQUE["paye_sup_encouru"],
                    })
            except Exception:
                pass

    # 5. Extrêmes
    try:
        import numpy as np2
        f = Q.facteurs(paye_brut)
        for lag in f.columns:
            r = f[lag].dropna()
            r = r[r > 0]
            if len(r) < 4:
                continue
            lr = np2.log(r)
            med = lr.median()
            mad = (lr - med).abs().median() * 1.4826
            if mad <= 0:
                continue
            z = (lr - med) / mad
            for ay in z[z.abs() > Q.POLITIQUE["seuil_z"]].index:
                fac  = float(r[ay])
                fmed = float(np2.exp(med))
                lim  = float(np2.exp(med + np2.sign(z[ay]) * Q.POLITIQUE["seuil_z"] * mad))
                anomalies.append({
                    "id": f"ext_{ay}_{lag}",
                    "type": "extremes",
                    "titre": "🔵 Facteur extrême",
                    "triangle": "Paye (facteur)",
                    "survenance": int(ay),
                    "retard": int(lag),
                    "avant": round(fac, 4),
                    "score_z": round(float(z[ay]), 1),
                    "borne_robuste": round(lim, 4),
                    "mediane_col": round(fmed, 4),
                    "contexte": f"Facteur extrême : AY {ay}, retard {lag} → {fac:.4f} (z={float(z[ay]):.1f}, médiane={fmed:.4f}, borne={lim:.4f})",
                    "explication": f"Ce facteur s'écarte significativement des autres survenances (score z = {float(z[ay]):.1f}). Causes : gros sinistre, erreur de saisie, changement de portefeuille.",
                    "choix_possibles": Q.CHOIX["extremes"],
                    "descriptions": {c: DESC.get(c, c) for c in Q.CHOIX["extremes"]},
                    "defaut": Q.POLITIQUE["extremes"],
                })
    except Exception:
        pass

    return anomalies


def _decisions_vers_politique(decisions: dict, anomalies: list) -> dict:
    """Construit la politique finale à partir des décisions prises."""
    pol = dict(Q.POLITIQUE)
    # Pour chaque type, prendre le premier choix décidé
    for anomalie in anomalies:
        a_id = anomalie["id"]
        if a_id in decisions:
            pol[anomalie["type"]] = decisions[a_id]
    return pol


async def _finaliser_qualite(session_id: str, d, grcode, politique: dict = None) -> JSONResponse:
    """Lance le traitement Qualité avec la politique construite et retourne le résultat."""
    pol = dict(Q.POLITIQUE)
    if politique:
        pol.update(politique)

    try:
        paquet = Q.preparer(d, pol)
    except Exception as e:
        erreur(500, "Qualité", f"Échec : {e}")

    journal     = paquet.get("journal")
    journal_lst = clean(journal) if journal is not None and len(journal) else []

    if paquet["statut"] == "BLOQUANT" or "triangles" not in paquet:
        return JSONResponse(clean({
            "type": "resultat",
            "qualite": {"agent": "Qualité", "statut": "BLOQUANT",
                        "raison": paquet.get("raison", ""), "journal": journal_lst},
            "session_id": session_id,
        }))

    T    = paquet["triangles"]
    paye = T["Paye"]
    long_ = (paye.stack().rename("montant_cumule").reset_index()
               .rename(columns={"AccidentYear": "annee_survenance", "DevelopmentLag": "annee_developpement"}))
    long_.columns = ["annee_survenance", "annee_developpement", "montant_cumule"]
    primes = []
    if "Primes" in T:
        primes = [{"annee_survenance": int(a), "prime_acquise": float(v)} for a, v in T["Primes"].items() if pd.notna(v)]

    if session_id in _SESSIONS:
        del _SESSIONS[session_id]

    return JSONResponse(clean({
        "type": "resultat",
        "session_id": session_id,
        "qualite": {
            "agent": "Qualité des données",
            "statut": paquet["statut"],
            "grcode": grcode,
            "assureur": _nom_assureur(d),
            "annee_evaluation": paquet["annee_evaluation"],
            "politique": paquet["politique"],
            "nb_corrections": len(journal_lst),
            "journal": journal_lst,
            "triangle_long": long_.to_dict(orient="records"),
            "primes": primes,
            "triangle": {
                "annees":  [int(a) for a in paye.index],
                "retards": [int(l) for l in paye.columns],
                "valeurs": paye.values.tolist(),
            },
            "nb_facteurs_exclus": int(T["Masque_exclusion"].values.sum()),
        },
    }))


@app.post("/qualite/diagnostiquer")
async def qualite_diagnostiquer(file: UploadFile = File(...),
                                grcode: Optional[int] = Form(None)):
    """
    Analyse le fichier et retourne la liste des anomalies SANS les corriger.
    Utilisé par l'interface interactive pour poser les questions à l'actuaire une à une.
    Retourne : {anomalies: [{type, contexte, survenance, retard, avant, choix_possibles, defaut, description}]}
    """
    nom = file.filename or "donnees.csv"
    suffixe = os.path.splitext(nom)[1].lower() or ".csv"
    with tempfile.NamedTemporaryFile(suffix=suffixe, delete=False) as tmp:
        tmp.write(await file.read())
        chemin = tmp.name
    try:
        brut = Q.charger_fichier(chemin)
        Q.MODE_INTERACTIF = False
        d = Q.normaliser(brut.copy(), verbose=False, mode_interactif=False)
    except Exception as e:
        erreur(422, "Qualité des données", f"Fichier inexploitable : {e}")
    finally:
        os.unlink(chemin)

    if "GRCODE" in d.columns:
        codes = d["GRCODE"].dropna().unique()
        if grcode is None:
            if len(codes) == 1:
                grcode = int(codes[0])
            elif len(codes) > 1:
                return JSONResponse({"statut": "choix_grcode",
                                     "grcode_disponibles": [int(c) for c in sorted(codes)],
                                     "message": f"Le fichier contient {len(codes)} assureurs. Choisissez un GRCODE."})
        d = d[d["GRCODE"] == grcode].copy()

    # Détecter les anomalies sans les corriger
    try:
        import numpy as _np
        annee_eval = int(d.AccidentYear.max())
        paye_brut = Q.construire_triangle(d, "Paid", annee_eval)
        enc_brut  = Q.construire_triangle(d, "Incurred", annee_eval)
        obs = Q.observe(paye_brut, annee_eval)

        anomalies = []

        # 1. Négatifs
        for nom_t, t in (("Paye", paye_brut), ("Encouru", enc_brut)):
            for i in range(t.shape[0]):
                for j in range(t.shape[1]):
                    if obs.iloc[i, j] and _np.isfinite(t.iloc[i, j]) and t.iloc[i, j] < 0:
                        anomalies.append({
                            "id": f"neg_{nom_t}_{i}_{j}",
                            "type": "negatifs",
                            "triangle": nom_t,
                            "survenance": int(t.index[i]),
                            "retard": int(t.columns[j]),
                            "avant": float(t.iloc[i, j]),
                            "contexte": f"{nom_t} négatif : survenance {t.index[i]}, retard {t.columns[j]} = {t.iloc[i, j]:,.0f}",
                            "choix_possibles": Q.CHOIX["negatifs"],
                            "defaut": Q.POLITIQUE["negatifs"],
                        })

        # 2. Manquants
        for nom_t, t in (("Paye", paye_brut), ("Encouru", enc_brut)):
            for i in range(t.shape[0]):
                for j in range(t.shape[1]):
                    if obs.iloc[i, j] and _np.isnan(t.iloc[i, j]):
                        anomalies.append({
                            "id": f"man_{nom_t}_{i}_{j}",
                            "type": "manquants",
                            "triangle": nom_t,
                            "survenance": int(t.index[i]),
                            "retard": int(t.columns[j]),
                            "avant": None,
                            "contexte": f"Valeur manquante dans {nom_t} : survenance {t.index[i]}, retard {t.columns[j]}",
                            "choix_possibles": Q.CHOIX["manquants"],
                            "defaut": Q.POLITIQUE["manquants"],
                        })

        # 3. Payé décroissant
        for i, ay in enumerate(paye_brut.index):
            for j in range(1, paye_brut.shape[1]):
                p0, p1 = paye_brut.iloc[i, j-1], paye_brut.iloc[i, j]
                if obs.iloc[i, j] and _np.isfinite(p0) and _np.isfinite(p1) and p1 < p0:
                    anomalies.append({
                        "id": f"dec_{i}_{j}",
                        "type": "paye_decroissant",
                        "triangle": "Paye",
                        "survenance": int(ay),
                        "retard": int(paye_brut.columns[j]),
                        "avant": float(p1),
                        "avant_precedent": float(p0),
                        "contexte": f"Payé cumulé décroissant : survenance {ay}, retard {paye_brut.columns[j]} = {p1:,.0f} < {p0:,.0f} (retard {paye_brut.columns[j-1]})",
                        "choix_possibles": Q.CHOIX["paye_decroissant"],
                        "defaut": Q.POLITIQUE["paye_decroissant"],
                    })

        # 4. Payé > Encouru
        for i, ay in enumerate(paye_brut.index):
            for j in range(paye_brut.shape[1]):
                p, e = paye_brut.iloc[i, j], enc_brut.iloc[i, j]
                if obs.iloc[i, j] and _np.isfinite(p) and _np.isfinite(e) and p > e * 1.0001:
                    anomalies.append({
                        "id": f"sup_{i}_{j}",
                        "type": "paye_sup_encouru",
                        "triangle": "Paye/Encouru",
                        "survenance": int(ay),
                        "retard": int(paye_brut.columns[j]),
                        "avant": float(e),
                        "paye": float(p),
                        "contexte": f"Payé ({p:,.0f}) > Encouru ({e:,.0f}) : survenance {ay}, retard {paye_brut.columns[j]}",
                        "choix_possibles": Q.CHOIX["paye_sup_encouru"],
                        "defaut": Q.POLITIQUE["paye_sup_encouru"],
                    })

        # 5. Extrêmes (sur les facteurs)
        f = Q.facteurs(paye_brut)
        import numpy as np2
        for lag in f.columns:
            r = f[lag].dropna(); r = r[r > 0]
            if len(r) < 4: continue
            lr = np2.log(r); med = lr.median(); mad = (lr - med).abs().median() * 1.4826
            if mad <= 0: continue
            z = (lr - med) / mad
            for ay in z[z.abs() > Q.POLITIQUE["seuil_z"]].index:
                fac = float(r[ay]); fmed = float(np2.exp(med))
                lim = float(np2.exp(med + np2.sign(z[ay]) * Q.POLITIQUE["seuil_z"] * mad))
                anomalies.append({
                    "id": f"ext_{ay}_{lag}",
                    "type": "extremes",
                    "triangle": "Paye (facteur)",
                    "survenance": int(ay),
                    "retard": int(lag),
                    "avant": round(fac, 4),
                    "score_z": round(float(z[ay]), 1),
                    "borne_robuste": round(lim, 4),
                    "mediane_col": round(fmed, 4),
                    "contexte": f"Facteur extrême : survenance {ay}, retard {lag} = {fac:.4f} (z={z[ay]:.1f}, borne={lim:.4f})",
                    "choix_possibles": Q.CHOIX["extremes"],
                    "defaut": Q.POLITIQUE["extremes"],
                })

    except Exception as e:
        erreur(500, "Qualité des données", f"Diagnostic impossible : {e}")

    # Ajouter les descriptions
    descriptions = {**Q.DESCRIPTION}
    for k, v in Q.DESC_REGLE.items():
        descriptions[f"{k[0]}__{k[1]}"] = v

    return JSONResponse(clean({
        "statut": "ok",
        "grcode": grcode,
        "nb_anomalies": len(anomalies),
        "anomalies": anomalies,
        "politique_defaut": Q.POLITIQUE,
        "descriptions": descriptions,
        "choix_disponibles": Q.CHOIX,
    }))


@app.post("/qualite")
async def qualite(file: UploadFile = File(...),
                  grcode: Optional[int] = Form(None),
                  politique: Optional[str] = Form(None)):
    """Nettoie le fichier. Pas de dialogue : la POLITIQUE (par défaut ou passée en JSON) s'applique."""
    nom = file.filename or "donnees.csv"
    suffixe = os.path.splitext(nom)[1].lower() or ".csv"
    with tempfile.NamedTemporaryFile(suffix=suffixe, delete=False) as tmp:
        tmp.write(await file.read())
        chemin = tmp.name
    try:
        brut = Q.charger_fichier(chemin)
        Q.MODE_INTERACTIF = False
        d = Q.normaliser(brut.copy(), verbose=False, mode_interactif=False)
    except Exception as e:                                    # format illisible / colonnes non reconnues
        erreur(422, "Qualité des données", f"Fichier inexploitable : {e}")
    finally:
        os.unlink(chemin)

    if "GRCODE" in d.columns:
        codes = d["GRCODE"].dropna().unique()
        if grcode is None:
            if len(codes) == 1:
                grcode = int(codes[0])
            else:
                erreur(422, "Qualité des données",
                       f"Le fichier contient {len(codes)} assureurs : précisez 'grcode' (ex. {list(map(int, codes[:5]))}).")
        d = d[d["GRCODE"] == grcode].copy()
        if d.empty:
            erreur(422, "Qualité des données", f"GRCODE {grcode} absent du fichier.")

    pol = dict(Q.POLITIQUE)
    if politique:
        try:
            pol.update(json.loads(politique))
        except Exception as e:
            erreur(422, "Qualité des données", f"'politique' n'est pas un JSON valide : {e}")

    try:
        paquet = Q.preparer(d, pol)
    except Exception as e:
        erreur(500, "Qualité des données", f"Échec de la préparation : {e}")

    journal = paquet.get("journal")
    journal_liste = clean(journal) if journal is not None and len(journal) else []
    if paquet["statut"] == "BLOQUANT" or "triangles" not in paquet:
        return JSONResponse(clean({"agent": "Qualité des données", "statut": "BLOQUANT",
                                   "raison": paquet.get("raison", ""), "journal": journal_liste}))

    T = paquet["triangles"]
    paye = T["Paye"]
    # --- format « long » attendu par l'agent Provisionnement (annee_survenance, annee_developpement, montant_cumule)
    long_ = (paye.stack().rename("montant_cumule").reset_index()
                 .rename(columns={"AccidentYear": "annee_survenance", "DevelopmentLag": "annee_developpement"}))
    long_.columns = ["annee_survenance", "annee_developpement", "montant_cumule"]
    primes = []
    if "Primes" in T:
        primes = [{"annee_survenance": int(a), "prime_acquise": float(v)} for a, v in T["Primes"].items() if pd.notna(v)]

    return JSONResponse(clean({
        "agent": "Qualité des données",
        "statut": paquet["statut"],                    # OK | ATTENTION (corrections appliquées)
        "grcode": grcode,
        "assureur": _nom_assureur(d),
        "annee_evaluation": paquet["annee_evaluation"],
        "politique": paquet["politique"],
        "nb_corrections": len(journal_liste),
        "journal": journal_liste,
        "triangle_long": long_.to_dict(orient="records"),            # -> Provisionnement
        "primes": primes,                                            # -> Provisionnement (BF)
        "triangle": {"annees": [int(a) for a in paye.index],         # -> Stress (matrice, NaN = futur)
                     "retards": [int(l) for l in paye.columns],
                     "valeurs": paye.values.tolist()},
        "nb_facteurs_exclus": int(T["Masque_exclusion"].values.sum()),
    }))


# --------------------------------------------------------------------------- 2) PROVISIONNEMENT
@app.post("/provisionnement")
async def provisionnement(payload: Dict[str, Any]):
    """Reçoit la sortie de /qualite. Utilise le triangle NETTOYÉ et les primes."""
    if payload.get("statut") == "BLOQUANT" or not payload.get("triangle_long"):
        erreur(422, "Provisionnement", "Données de l'agent Qualité absentes ou bloquantes.")
    try:
        from agents.agent_provisionnement import AgentProvisionnement      # tes fichiers (voir README)
    except ImportError as e:
        erreur(500, "Provisionnement",
               f"Dossier agents/ introuvable ({e}). Définir AGENTS_DIR (dossier contenant agents/). Voir README.")

    donnees = pd.DataFrame(payload["triangle_long"])
    donnees["annee_survenance"] = donnees["annee_survenance"].astype(int)
    donnees["annee_developpement"] = donnees["annee_developpement"].astype(int)
    primes = None
    if payload.get("primes"):
        primes = pd.DataFrame(payload["primes"]).set_index("annee_survenance")["prime_acquise"]
        primes.index = primes.index.astype(int)

    try:
        agent = AgentProvisionnement(donnees, primes=primes)
        sortie = agent.executer()
    except Exception as e:
        erreur(500, "Provisionnement", f"Échec du calcul : {e}")

    sortie = clean(sortie)
    try:
        sortie["reserve_par_annee"] = clean(agent.reserve)       # Chain-Ladder seul vs réserve retenue
    except Exception:
        sortie["reserve_par_annee"] = []
    sortie["qualite_reprise"] = {"statut": payload.get("statut"), "nb_corrections": payload.get("nb_corrections")}
    return JSONResponse(sortie)


# --------------------------------------------------------------------------- 3) STRESS
@app.post("/stress")
async def stress(payload: Dict[str, Any]):
    """payload = {question, qualite:{triangle,...}, provisionnement:{...}}"""
    question = (payload.get("question") or "").strip()
    qual = payload.get("qualite") or {}
    prov = payload.get("provisionnement") or {}
    tri = qual.get("triangle")
    if not tri:
        erreur(422, "Scénarios & Stress", "Triangle nettoyé (sortie de l'agent Qualité) manquant.")
    if not question:
        return JSONResponse({"agent": "Scénarios & Stress", "statut": "clarification_requise",
                             "message": "Aucune question de scénario fournie (ex. « facteurs +10 % », « inflation 3 % à 5 % », « taux -100 pb »)."})

    annees = np.array(tri["annees"], dtype=int)
    valeurs = np.array([[np.nan if v is None else v for v in ligne] for ligne in tri["valeurs"]], dtype=float)
    pf = S.Portfolio(name=f"GRCODE {qual.get('grcode', 'n/a')} (triangle nettoyé par l'agent Qualité)",
                     ay=annees, tri_main=valeurs, tri_paid=valeurs, main_col="CumPaidLoss",
                     unit=S.CONFIG["UNITE"], actual_main=None, posted_reserve=None)
    try:
        engine = S.StressEngine(pf, S.CONFIG)
        rapport = S.agent_scenarios_stress(question, engine=engine, use_llm=False)
    except Exception as e:
        erreur(500, "Scénarios & Stress", f"Échec du calcul : {e}")
    rapport = clean(rapport)

    # ---- Lien avec l'agent Provisionnement : on stresse la réserve RETENUE, pas seulement le Chain-Ladder
    if rapport.get("statut") == "ok" and prov.get("ibnr_retenu_total") is not None:
        cl_stress_base = rapport["provision"]["base"]
        delta = rapport["provision"]["delta"]
        retenu = float(prov["ibnr_retenu_total"])
        cl_prov = prov.get("ibnr_chain_ladder_total")
        ecart_pct = None if not cl_prov else (cl_stress_base - cl_prov) / abs(cl_prov) * 100
        lien = {
            "ibnr_retenu_provisionnement": retenu,
            "ibnr_chain_ladder_provisionnement": cl_prov,
            "provision_base_chain_ladder_stress": cl_stress_base,
            "ecart_coherence_pct": ecart_pct,
            "ibnr_retenu_stresse_approx": retenu + delta,
            "delta_applique": delta,
            "decisions_provisionnement": prov.get("decisions", []),   # méthode choisie + raison, par année
            "note": "Approximation : le choc calculé sur Chain-Ladder est ajouté à la réserve retenue "
                    "(mélange CL/BF choisi par l'agent Provisionnement).",
        }
        rapport["lien_provisionnement"] = lien
        if ecart_pct is not None and abs(ecart_pct) > 1.0:
            rapport.setdefault("alertes", []).append(
                f"Incohérence : le Chain-Ladder du module Stress diffère de {ecart_pct:+.1f} % de celui de l'agent "
                "Provisionnement (méthodes de calcul des facteurs ou données différentes).")
    # ---- alertes héritées des deux agents amont (traçabilité de bout en bout)
    rapport["alertes_heritees"] = {"provisionnement": prov.get("alertes", []),
                                   "qualite_nb_corrections": qual.get("nb_corrections")}
    return JSONResponse(rapport)


@app.post("/deep_learning")
async def deep_learning(payload: Dict[str, Any]):
    """
    Estimation alternative de l'IBNR par Deep Learning (MLP scikit-learn).

    Reçoit les sorties des agents Qualité et Provisionnement et les exploite directement —
    pas besoin de re-lire le fichier CSV brut.

    payload :
      - qualite         : sortie de /qualite  (triangle_long + primes + triangle, déjà nettoyé)
      - provisionnement : sortie de /provisionnement  (ibnr_retenu_total, decisions, etc.)
      - csv_base64      : fichier CSV multi-assureurs encodé base64 (optionnel, pour enrichir le corpus)

    Fonctionnement :
      1. Reconstruit le triangle cible depuis qual["triangle_long"] + qual["primes"] (déjà nettoyé par Qualité)
      2. Si csv_base64 fourni : charge les autres assureurs comme corpus d'entraînement
      3. Sinon : mode dégradé (corpus = triangle cible seul → statut refuse, pas assez de triangles)
      4. Vérifie la cohérence avec prov["ibnr_chain_ladder_total"]
    """
    from core.deep_learning_core import (
        charger_corpus, choisir_cible, AgentDeepLearning, CONFIG_DEFAUT, tronquer
    )
    import base64, io as _io

    qual = payload.get("qualite") or {}
    prov = payload.get("provisionnement")
    grcode = qual.get("grcode") or 0

    if not qual.get("triangle_long"):
        erreur(422, "Deep Learning", "Sortie de l'agent Qualité (triangle_long) manquante.")

    # ── 1. Reconstruire le triangle cible depuis la sortie de l'agent Qualité ──
    # On utilise le triangle NETTOYÉ, pas le fichier brut
    long_ = pd.DataFrame(qual["triangle_long"])
    primes_list = qual.get("primes", [])
    annee0 = int(long_["annee_survenance"].min())
    N_OR = CONFIG_DEFAUT["N_ORIGINES"]

    # Matrice NxN depuis triangle_long
    tri_cible = np.full((N_OR, N_OR), np.nan)
    for _, r in long_.iterrows():
        i = int(r["annee_survenance"]) - annee0
        j = int(r["annee_developpement"]) - 1
        if 0 <= i < N_OR and 0 <= j < N_OR and r["montant_cumule"] is not None:
            val = r["montant_cumule"]
            tri_cible[i, j] = float(val) if not (isinstance(val, float) and np.isnan(val)) else np.nan

    # Appliquer le masque anti-fuite (garder seulement i+j <= N_OR-1)
    tri_cible = tronquer(tri_cible, N_OR - 1)

    # Vecteur de primes depuis qual["primes"]
    prime_cible = np.zeros(N_OR)
    for p in primes_list:
        i = int(p["annee_survenance"]) - annee0
        if 0 <= i < N_OR:
            prime_cible[i] = float(p["prime_acquise"])

    # Lignes utilisables (prime > 0, tous paiements connus > 0)
    lignes_ok = np.array([
        bool(prime_cible[a] > 0)
        and bool(np.all(np.isfinite(tri_cible[a, :N_OR - a]))
                 and np.all(tri_cible[a, :N_OR - a] > 0))
        for a in range(N_OR)
    ])

    # Avec réel : inconnu en production (pas de futur), on met False
    avec_reel = np.zeros(N_OR, dtype=bool)

    cible = {
        "id":        grcode,
        "assureur":  f"GRCODE {grcode} (triangle nettoyé par l'agent Qualité)",
        "tri":       tri_cible,
        "full":      tri_cible.copy(),   # pas de futur connu en production
        "prime":     prime_cible,
        "lignes_ok": lignes_ok,
        "avec_reel": avec_reel,
        "eligible":  int(lignes_ok.sum()) >= CONFIG_DEFAUT["MIN_LIGNES_VALIDES"],
    }

    # ── 2. Construire le corpus d'entraînement ─────────────────────────────
    # Priorité : csv_base64 (multi-assureurs) → corpus riche (entraînement complet)
    #            sinon : corpus = [cible] seul → refuse (pas assez de triangles)
    corpus = [cible]   # la cible est toujours présente mais JAMAIS dans l'entraînement

    if payload.get("csv_base64"):
        try:
            raw = base64.b64decode(payload["csv_base64"])
            df_corpus = pd.read_csv(_io.BytesIO(raw))
            cfg_corpus = {**CONFIG_DEFAUT, "ANNEE_PREMIERE_SURVENANCE": int(df_corpus["AccidentYear"].min())}
            corpus_extra = charger_corpus(df_corpus, cfg_corpus)
            # Ajouter uniquement les assureurs DIFFÉRENTS de la cible
            ids_extra = {e["id"] for e in corpus_extra if e["id"] != grcode}
            corpus += [e for e in corpus_extra if e["id"] in ids_extra]
        except Exception as e:
            # Corpus enrichi échoue → mode dégradé (refuse attendu)
            pass

    cfg = {**CONFIG_DEFAUT, "ANNEE_PREMIERE_SURVENANCE": annee0}

    # ── 3. Lien avec Provisionnement : annoter la cible avec les sorties ──
    # Le DL vérifiera la cohérence de son propre CL avec ibnr_chain_ladder_total
    # et intégrera ibnr_retenu_total dans son rapport
    prov_pour_dl = prov  # None si non fourni

    # ── 4. Exécuter l'agent ────────────────────────────────────────────────
    try:
        agent = AgentDeepLearning(corpus, cible,
                                  sortie_provisionnement=prov_pour_dl,
                                  cfg=cfg)
        sortie = agent.executer()
    except Exception as e:
        erreur(500, "Deep Learning", f"Échec du calcul : {e}")

    # ── 5. Enrichir la sortie avec les liens Qualité/Provisionnement ───────
    sortie = clean(sortie)
    sortie["liens_agents_amont"] = {
        "qualite_statut":        qual.get("statut"),
        "qualite_nb_corrections": qual.get("nb_corrections", 0),
        "qualite_nb_facteurs_exclus": qual.get("nb_facteurs_exclus", 0),
        "provisionnement_statut": prov.get("statut") if prov else None,
        "provisionnement_ibnr_retenu": prov.get("ibnr_retenu_total") if prov else None,
        "provisionnement_methodes": {
            d["annee_survenance"]: d["methode"]
            for d in (prov.get("decisions") or [])
        } if prov else {},
        "note": (
            "Triangle utilisé = sortie nettoyée de l'agent Qualité (corrections appliquées). "
            "Cohérence vérifiée avec ibnr_chain_ladder_total de l'agent Provisionnement."
        ),
    }

    return JSONResponse(sortie)


@app.post("/ask")
async def ask(payload: Dict[str, Any]):
    """
    Endpoint /ask : même chose que /rag mais génère une réponse rédigée par le LLM.
    Retourne result (texte rédigé), sources_citees, sources, warnings.
    Alias de /rag avec generer=True.
    """
    payload = {**payload, "generer": True}
    return await rag(payload)


@app.post("/rag")
async def rag(payload: Dict[str, Any]):
    """
    Agent RAG réglementaire (Solvabilité II / IFRS 17).

    payload :
      question   : str  — question en langage naturel (avec ou sans sigles)
      k          : int  — nombre de passages à retourner (défaut 5)
      generer    : bool — appelle le LLM pour rédiger une réponse (défaut False)
      groq_key   : str  — clé Groq (optionnel, sinon var env RAG_GROQ_KEY)
      gemini_key : str  — clé Gemini (optionnel, sinon var env RAG_GEMINI_KEY)

    Retourne :
      status, result, llm, reformulation, sources, sources_citees, warnings, mode
    """
    from core.rag_core import get_moteur

    question   = (payload.get("question") or "").strip()
    k          = int(payload.get("k", 5))
    avec_llm   = bool(payload.get("generer", False))
    groq_key   = payload.get("groq_key")
    gemini_key = payload.get("gemini_key")

    if not question:
        erreur(422, "RAG réglementaire", "Champ 'question' manquant.")

    moteur = get_moteur()
    if avec_llm:
        sortie = moteur.repondre(question, k=k, groq_key=groq_key, gemini_key=gemini_key)
    else:
        res = moteur.chercher(question, k=k)
        sortie = {
            "status":        res["status"],
            "result":        None,
            "llm":           None,
            "reformulation": {"sigles": None, "llm": None},
            "sources":       res.get("sources") or res.get("passages") or [],
            "sources_citees": None,
            "warnings":      res["warnings"],
            "mode":          res.get("mode"),
        }

    sortie["agent"] = "RAG réglementaire"
    # Normaliser : toujours utiliser "sources" (pas "passages") pour cohérence
    if "passages" in sortie and "sources" not in sortie:
        sortie["sources"] = sortie.pop("passages")
    return JSONResponse(clean(sortie))


@app.get("/sante")
def sante():
    return {"statut": "ok", "agents": ["qualite", "provisionnement", "stress", "deep_learning", "rag"]}
