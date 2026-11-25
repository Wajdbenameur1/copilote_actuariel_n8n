"""
Orchestrateur central du Copilote Actuariel (rapport §4).

Interprète la demande en langage naturel, sélectionne UNIQUEMENT les agents
nécessaires, les enchaîne dans le bon ordre, et retourne un rapport consolidé.

Architecture hiérarchique (rapport §4) :
  Utilisateur -> Orchestrateur -> [Qualité -> Provisionnement -> Stress / RAG]
                               -> Validation -> Reporting -> Utilisateur

Orchestration sélective (rapport §5.3) :
  Scénario 1 (question réglementaire) : RAG + Reporting
  Scénario 2 (stress IBNR)            : Qualité + Provisionnement + Stress + Validation
  Scénario 3 (comparaison méthodes)   : Qualité + Provisionnement + Validation

Points d'entrée :
  POST /orchestrer   multipart: file (opt), grcode, question  -> rapport unifié
  GET  /orchestrer/sante                                      -> état des agents
"""

from __future__ import annotations

import io
import json
import os
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from starlette.datastructures import UploadFile as SUploadFile

import api_agents as A

router = APIRouter(prefix="/orchestrer", tags=["orchestrateur"])

# ---------------------------------------------------------------------------
# 1. ROUTEUR — quels agents activer ?  (rapport §5.3 — orchestration sélective)
# ---------------------------------------------------------------------------

_KW_STRESS = (
    "facteur", "developpement", "développement", "chain", "cadence",
    "inflation", "taux", " pb ", "bps", "points de base",
    "scenario", "scénario", "stress", "choc",
    "hausse", "baisse", "augmente", "diminue",
)
_KW_RAG = (
    "solvabilité", "solvabilite", "eiopa", "best estimate", "risk margin",
    "qrt", "sfcr", "réglementaire", "reglementaire", "exigence", "directive",
    "provision technique", "scr", "mcr", "orsa", "pilier",
)
_KW_PROV = (
    "ibnr", "ultimate", "provision", "réserve", "reserve",
    "chain-ladder", "mack", "bornhuetter", " bf ", "sinistre",
    "calcul", "estimer", "triangle",
)
_KW_DL = (
    "deep learning", "deep-learning", "réseau", "reseau", "mlp",
    "neural", "neuronal", "machine learning", "modèle alternatif",
    "modele alternatif", "apprentissage", "dl", "alternative",
)

_KW_DOMAINE_ACTUARIEL = (
    "actuari", "assur", "sinistre", "ibnr", "psap", "triangle",
    "chain-ladder", "chain ladder", "mack", "bornhuetter",
    "best estimate", "risk margin", "solvabil", "eiopa", "ifrs",
    "tarification", "prime pure", "tweedie", "glm", "marge de risque",
    "provision", "réserve", "reserve", "réassurance", "reassurance",
    "indemnisation", "claims reserving", "capital de solvabilité",
    "non-vie", "non vie", "fréquence des sinistres", "frequence des sinistres",
    "deep learning", "deep-learning", "machine learning", "réseau de neurones",
    "reseau de neurones", "mlp", "inflation", "stress", "scénario", "scenario",
    "facteurs de développement", "facteurs de developpement", "fonds propres",
)


def _est_dans_domaine(question: str) -> bool:
    """Évite de lancer les agents actuariels pour une demande clairement hors sujet."""
    q = (question or "").strip().lower()
    return any(terme in q for terme in _KW_DOMAINE_ACTUARIEL)


def _router(question: str, a_fichier: bool) -> Dict[str, bool]:
    """
    Routeur central — active UNIQUEMENT les agents nécessaires.
    Peut combiner RAG + Provisionnement si fichier ET question réglementaire.
    """
    q = (question or "").lower()
    stress = any(kw in q for kw in _KW_STRESS)
    rag    = any(kw in q for kw in _KW_RAG)
    dl     = any(kw in q for kw in _KW_DL) or (a_fichier and not q)
    prov   = a_fichier and (any(kw in q for kw in _KW_PROV) or stress or dl or not q)
    return {
        "qualite":         a_fichier,                    # toujours si fichier
        "provisionnement": prov,                         # fichier + mot-clé actuariel
        "stress":          stress and a_fichier,         # fichier + mot-clé stress
        "deep_learning":   dl and a_fichier,             # fichier + mot-clé DL (ou vide)
        "rag":             rag,                          # toujours si mot-clé réglementaire
    }


def _motif(actifs: Dict[str, bool]) -> str:
    noms = {
        "qualite":         "Qualité des données",
        "provisionnement": "Provisionnement actuariel",
        "stress":          "Scénarios & Stress",
        "deep_learning":   "Deep Learning",
        "rag":             "RAG réglementaire",
    }
    choisis = [noms[k] for k, v in actifs.items() if v]
    return "Agents activés : " + (", ".join(choisis) if choisis else "aucun")


# ---------------------------------------------------------------------------
# 2. AGENT RAG réglementaire  (rapport §3 — stub local, à brancher Qdrant/Chroma)
# ---------------------------------------------------------------------------

_CORPUS_LOCAL: Dict[str, str] = {
    "best estimate": (
        "Best Estimate (Art. 77 Dir. 2009/138/CE) : valeur actuelle probable des flux "
        "de trésorerie futurs liés aux engagements, sans marge de prudence, actualisée "
        "avec la courbe des taux sans risque publiée par l'EIOPA."
    ),
    "risk margin": (
        "Marge de risque (Art. 77) : complément du Best Estimate. Calculée par la "
        "méthode CoC (cost-of-capital, taux EIOPA = 6 %) sur le SCR résiduel jusqu'à "
        "extinction des engagements."
    ),
    "provision technique": (
        "Provisions techniques Solvabilité II (Art. 76) = Best Estimate + Marge de "
        "risque. Calculées de manière prudente, fiable et objective."
    ),
    "scr": (
        "SCR — Solvency Capital Requirement (Art. 101) : capital couvrant les risques "
        "à horizon 1 an avec un niveau de confiance de 99,5 %."
    ),
    "mcr": (
        "MCR — Minimum Capital Requirement (Art. 128-131) : seuil plancher ; "
        "en deçà, l'autorité de contrôle retire l'agrément."
    ),
    "qualité des données": (
        "Qualité des données (Art. 82 + Guidelines EIOPA) : données appropriées, "
        "complètes et exactes. Toute lacune documentée avec les ajustements."
    ),
    "ibnr": (
        "IBNR — Incurred But Not Reported : sinistres survenus mais non encore déclarés. "
        "Composante centrale des PSAP (provisions pour sinistres à payer) sous Solvabilité II."
    ),
    "orsa": (
        "ORSA — Own Risk and Solvency Assessment (Art. 45) : évaluation interne des "
        "risques et de la solvabilité, au minimum annuelle."
    ),
    "sfcr": (
        "SFCR — Solvency and Financial Condition Report (Art. 51) : rapport public "
        "annuel sur la situation de solvabilité de l'assureur."
    ),
}


def _agent_rag(question: str) -> Dict[str, Any]:
    """
    Agent RAG réglementaire (rapport §3).
    Règle anti-hallucination : si rien trouvé, on le signale sans inventer (§7.5).
    Stub local — remplacer par appel Qdrant/Chroma pour le retrieval sémantique.
    """
    q = question.lower()
    passages = [
        {"source": "Directive Solvabilité II / EIOPA",
         "motcle": kw, "passage": texte, "score": 1.0}
        for kw, texte in _CORPUS_LOCAL.items() if kw in q
    ]
    if not passages:
        return {
            "agent": "RAG réglementaire",
            "statut": "non_trouve",
            "question": question,
            "message": (
                "Aucun passage réglementaire trouvé. "
                "Précisez un concept Solvabilité II "
                "(Best Estimate, SCR, IBNR, provisions techniques, etc.)."
            ),
            "passages": [],
        }
    return {
        "agent": "RAG réglementaire",
        "statut": "ok",
        "question": question,
        "nb_passages": len(passages),
        "passages": passages,
        "note": "Stub local — connecter Qdrant/Chroma pour le retrieval sémantique complet.",
    }


# ---------------------------------------------------------------------------
# 3. AGENT VALIDATION  (déterministe, aucun LLM — rapport §4.1)
# ---------------------------------------------------------------------------

def _agent_validation(
    q_out: Optional[Dict],
    p_out: Optional[Dict],
    s_out: Optional[Dict],
    dl_out: Optional[Dict] = None,
) -> Dict[str, Any]:
    """Contrôles de cohérence entre les agents (rapport §4.1 — isolation des erreurs)."""
    controles: List[Dict[str, Any]] = []

    def ctrl(nom: str, ok: bool, detail: str, grave: bool = False) -> None:
        controles.append({
            "controle": nom,
            "resultat": "OK" if ok else ("ECHEC" if grave else "RESERVE"),
            "detail": detail,
        })

    # Qualité
    if q_out:
        nb   = max(len(q_out.get("triangle_long", [])), 1)
        part = q_out.get("nb_corrections", 0) / nb
        ctrl("Qualité : corrections < 5 %", part < 0.05,
             f"{q_out.get('nb_corrections', 0)} / {nb} cellules ({part:.1%})")

    # Provisionnement
    if p_out:
        ibr  = p_out.get("ibnr_retenu_total")
        ibcl = p_out.get("ibnr_chain_ladder_total")
        ctrl("IBNR retenu positif",
             ibr is not None and ibr >= 0, f"IBNR retenu = {ibr}", grave=True)
        if ibr and ibcl:
            e = (ibr - ibcl) / ibcl
            ctrl("Ecart retenu vs CL < 25 %", abs(e) < 0.25, f"ecart {e:+.1%}")
        cv = p_out.get("cv_mack")
        if cv is not None:
            ctrl("CV Mack < 15 %", cv < 0.15, f"CV = {cv:.1%}")
        bt = p_out.get("backtest_erreur_relative")
        if bt is not None:
            ctrl("Backtest erreur < 10 %", bt < 0.10, f"erreur = {bt:.1%}")

    # Cohérence Stress / Provisionnement
    if s_out and s_out.get("statut") == "ok":
        lien = s_out.get("lien_provisionnement") or {}
        e    = lien.get("ecart_coherence_pct")
        if e is not None:
            ctrl("Cohérence Stress/Provisionnement", abs(e) <= 1.0,
                 f"ecart CL = {e:+.2f} %", grave=abs(e) > 5)

    # Cohérence Deep Learning / Provisionnement
    if dl_out and dl_out.get("statut") in ("ok", "indicatif") and p_out:
        ibr_dl  = dl_out.get("ibnr_dl_total")
        ibr_ret = p_out.get("ibnr_retenu_total")
        ibr_cl_dl  = dl_out.get("ibnr_chain_ladder_total")
        ibr_cl_prov = p_out.get("ibnr_chain_ladder_total")
        if ibr_cl_dl and ibr_cl_prov:
            ecart_cl = abs(ibr_cl_dl / ibr_cl_prov - 1)
            ctrl("Cohérence DL/Provisionnement (CL)", ecart_cl <= 0.01,
                 f"écart CL = {ecart_cl:.2%}", grave=ecart_cl > 0.05)
        if ibr_dl and ibr_ret:
            ecart_dl = abs(ibr_dl / ibr_ret - 1)
            ctrl("Ecart IBNR DL vs retenu < 15 %", ecart_dl < 0.15,
                 f"DL={ibr_dl:,.0f} vs retenu={ibr_ret:,.0f} ({ecart_dl:+.1%})")
        if dl_out.get("statut") == "indicatif":
            controles.append({"controle": "Deep Learning : statut indicatif",
                               "resultat": "RESERVE",
                               "detail": "DL ne bat pas CL de façon nette — contrôle de cohérence uniquement"})

    if not controles:
        controles.append({"controle": "Aucun contrôle applicable",
                          "resultat": "NON_EVALUE", "detail": ""})

    verdict = (
        "NON_VALIDE"
        if any(c["resultat"] == "ECHEC" for c in controles) else
        "VALIDE_AVEC_RESERVES"
        if any(c["resultat"] == "RESERVE" for c in controles) else
        "VALIDE"
    )
    return {"agent": "Validation", "verdict": verdict, "controles": controles}


# ---------------------------------------------------------------------------
# 4. AGENT REPORTING  (synthèse finale — rapport §4.1)
# ---------------------------------------------------------------------------

def _agent_reporting(
    question: str,
    actifs: Dict[str, bool],
    q_out:  Optional[Dict],
    p_out:  Optional[Dict],
    s_out:  Optional[Dict],
    rag_out: Optional[Dict],
    validation: Dict,
    dl_out: Optional[Dict] = None,
) -> str:
    """
    Génère un résumé textuel traçable (rapport §4.1).
    Tous les chiffres viennent des agents déterministes — aucun inventé ici.
    """
    lignes: List[str] = []
    if question:
        lignes.append(f"Question : {question}")
    lignes.append(_motif(actifs))

    # Qualité
    if q_out:
        lignes.append(
            f"[Qualité] statut={q_out.get('statut')}  "
            f"corrections={q_out.get('nb_corrections', 0)}  "
            f"facteurs exclus={q_out.get('nb_facteurs_exclus', 0)}"
        )

    # Provisionnement
    if p_out:
        ibr  = p_out.get("ibnr_retenu_total")
        ibcl = p_out.get("ibnr_chain_ladder_total")
        cv   = p_out.get("cv_mack")
        if ibr is not None:
            lignes.append(
                f"[Provisionnement] statut={p_out.get('statut')}  "
                f"IBNR retenu={ibr:,.0f}  CL seul={ibcl:,.0f}"
            )
        else:
            lignes.append("[Provisionnement] calcul refusé")
        if cv is not None:
            lignes.append(f"  Incertitude Mack : CV={cv:.1%}")
        for d in (p_out.get("decisions") or [])[:10]:
            lignes.append(
                f"  AY {d['annee_survenance']} : {d['methode']:<22} "
                f"IBNR={d['ibnr']:>12,.0f}  ({d['raison']})"
            )
        for a in (p_out.get("alertes") or []):
            lignes.append(f"  ALERTE : {a}")

    # Deep Learning
    if dl_out:
        st = dl_out.get("statut", "?")
        if st in ("ok", "indicatif"):
            ibr_dl  = dl_out.get("ibnr_dl_total")
            ibr_min = dl_out.get("ibnr_dl_min")
            ibr_max = dl_out.get("ibnr_dl_max")
            ecart   = dl_out.get("ecart_vs_chain_ladder_pct")
            bt      = dl_out.get("backtest") or {}
            lignes.append(
                f"[Deep Learning] statut={st}  "
                f"IBNR DL={ibr_dl:,.0f}  fourchette=[{ibr_min:,.0f} – {ibr_max:,.0f}]  "
                f"écart vs CL={ecart:+.1f} %"
            )
            lignes.append(
                f"  Backtest ({bt.get('assureurs_test',0)} assureurs) : "
                f"WAPE CL={bt.get('wape_reserve_chain_ladder_pct',0):.1f} % / "
                f"DL={bt.get('wape_reserve_dl_pct',0):.1f} %  "
                f"(victoire DL={bt.get('taux_victoire_dl_pct',0):.0f} %  "
                f"gain={bt.get('gain_dl_vs_chain_ladder_pct',0):+.1f} %)"
            )
            for a in (dl_out.get("alertes") or []):
                lignes.append(f"  ALERTE DL : {a}")
        elif st == "refuse":
            raison = (dl_out.get("alertes") or ["refus sans détail"])[0]
            lignes.append(f"[Deep Learning] REFUSÉ — {raison}")

    # Stress
    if s_out:
        if s_out.get("statut") == "ok":
            prov = s_out.get("provision", {})
            lignes.append(
                f"[Stress] {s_out.get('question', '')} | "
                f"Base={prov.get('base', 0):,.0f}  "
                f"Stressé={prov.get('stress', 0):,.0f}  "
                f"Delta={prov.get('delta', 0):+,.0f} "
                f"({prov.get('delta_pct') or 0:+.1f} %)"
            )
            annees = s_out.get("annees_les_plus_sensibles") or []
            if annees:
                lignes.append(f"  Années les plus touchées : {', '.join(map(str, annees[:3]))}")
        elif s_out.get("statut") == "clarification_requise":
            lignes.append(f"[Stress] clarification requise : {s_out.get('message', '')}")
        for a in (s_out.get("alertes") or []):
            lignes.append(f"  ALERTE stress : {a}")

    # RAG
    if rag_out:
        status = rag_out.get("status") or rag_out.get("statut")
        toutes_sources = rag_out.get("sources") or []
        citees_idx = rag_out.get("sources_citees") or []
        # Afficher uniquement les sources citées par le LLM (ou toutes si pas de LLM)
        if citees_idx:
            sources_a_afficher = [toutes_sources[i-1] for i in citees_idx
                                  if 0 < i <= len(toutes_sources)]
        else:
            sources_a_afficher = toutes_sources[:3]

        if status == "ok":
            result = rag_out.get("result")
            llm    = rag_out.get("llm")
            lignes.append(
                f"[RAG réglementaire] mode={rag_out.get('mode','?')}  "
                f"LLM={llm or 'retrieval seul'}  "
                f"sources citées={len(citees_idx) or len(sources_a_afficher)}"
            )
            if result:
                # Réponse rédigée — c'est la valeur principale
                lignes.append(f"  Réponse : {result}")
            for i, p in enumerate(sources_a_afficher, 1):
                corpus  = p.get("corpus", "")
                article = p.get("article", "")
                titre   = p.get("titre_article", "")[:50]
                lignes.append(f"  [{i}] {corpus} Art.{article} — {titre}")
            for w in (rag_out.get("warnings") or []):
                lignes.append(f"  ⚠ {w[:100]}")
        elif status == "no_source":
            lignes.append("[RAG réglementaire] pas de source — question hors domaine réglementaire.")
        else:
            lignes.append(f"[RAG réglementaire] {rag_out.get('message', status)}")

    # Validation
    lignes.append(f"[Validation] verdict={validation.get('verdict')}")
    for c in validation.get("controles", []):
        if c["resultat"] != "OK":
            lignes.append(f"  {c['resultat']} — {c['controle']} : {c['detail']}")

    lignes.append("Aide à la décision : résultat soumis à validation actuarielle.")
    return "\n".join(lignes)


# ---------------------------------------------------------------------------
# 5. ENDPOINT PRINCIPAL  (rapport §8.2 — workflow de bout en bout)
# ---------------------------------------------------------------------------

@router.post("")
async def orchestrer(
    question:    str            = Form(default=""),
    grcode:      Optional[int]  = Form(default=None),
    politique:   Optional[str]  = Form(default=None),
    corpus_path: Optional[str]  = Form(default=None),  # chemin disque vers CSV multi-assureurs pour le DL
    file: Optional[UploadFile]  = File(default=None),
) -> JSONResponse:
    """
    Point d'entrée unique du Copilote (rapport §8.2).

    Body multipart/form-data :
      question  : demande en langage naturel (ex. "IBNR si facteurs +10 % ?")
      grcode    : code assureur (si le fichier contient plusieurs compagnies)
      politique : JSON de politique qualité (optionnel)
      file      : triangle CSV / XLSX / PDF (optionnel)

    Flux :
      Routeur -> Qualité -> Provisionnement -> Stress -> RAG -> Validation -> Rapport
    """
    a_fichier = file is not None and file.filename not in (None, "")
    if question.strip() and not _est_dans_domaine(question):
        message = (
            "Cette question est hors de mon domaine. Je suis spécialisé en actuariat et assurance : "
            "provisionnement des sinistres (IBNR), triangles de développement, méthodes actuarielles, "
            "Solvabilité II et analyse des données d’assurance."
        )
        return JSONResponse({
            "orchestrateur": "Copilote Actuariel",
            "statut": "HORS_DOMAINE",
            "question": question,
            "agents_actives": {
                "qualite": False,
                "provisionnement": False,
                "stress": False,
                "deep_learning": False,
                "rag": False,
            },
            "qualite": None,
            "provisionnement": None,
            "stress": None,
            "deep_learning": None,
            "rag": None,
            "validation": None,
            "rapport": message,
            "trace": [f"Demande : {question!r}", "Demande hors du domaine actuariel : aucun agent lancé."],
        })

    actifs    = _router(question, a_fichier)
    trace: List[str] = [f"Demande : {question!r}", _motif(actifs)]
    contenu: bytes = b""  # contenu brut du fichier, conservé pour le DL

    # ── Qualité ──────────────────────────────────────────────────────────────
    q_out: Optional[Dict] = None
    if actifs["qualite"]:
        contenu = await file.read()

        # ── Détecter les GRCODEs disponibles dans le fichier ──────────────
        if grcode is None:
            try:
                import tempfile as _tmp, os as _os
                suf = _os.path.splitext(file.filename or "data.csv")[1].lower() or ".csv"
                with _tmp.NamedTemporaryFile(suffix=suf, delete=False) as _t:
                    _t.write(contenu); _chemin = _t.name
                try:
                    import pandas as _pd
                    if suf in (".xlsx", ".xls"):
                        _df = _pd.read_excel(_chemin, nrows=1000)
                    else:
                        _df = _pd.read_csv(_chemin, nrows=1000)
                    # Chercher une colonne GRCODE (insensible à la casse)
                    _gcol = next((c for c in _df.columns if c.upper() == "GRCODE"), None)
                    if _gcol:
                        _codes = sorted([int(c) for c in _df[_gcol].dropna().unique()])
                        if len(_codes) > 1:
                            # Plusieurs assureurs → demander clarification
                            _os.unlink(_chemin)
                            return JSONResponse({
                                "orchestrateur": "Copilote Actuariel",
                                "statut": "CLARIFICATION",
                                "needs_clarification": {
                                    "question": "Le fichier contient plusieurs assureurs. Pour quel GRCODE souhaitez-vous l'analyse ?",
                                    "options": [str(c) for c in _codes],
                                    "type": "grcode",
                                },
                                "grcode_disponibles": _codes,
                                "trace": trace,
                            })
                        elif len(_codes) == 1:
                            grcode = _codes[0]
                            trace.append(f"GRCODE détecté automatiquement : {grcode}")
                finally:
                    try: _os.unlink(_chemin)
                    except Exception: pass
            except Exception:
                pass  # si la détection échoue, on laisse l'API Qualité gérer

        up = SUploadFile(file=io.BytesIO(contenu), filename=file.filename)
        try:
            resp  = await A.qualite(file=up, grcode=grcode, politique=politique)
            q_out = json.loads(resp.body)
        except HTTPException as exc:
            return JSONResponse(
                {"statut": "erreur", "agent": "Qualité des données",
                 "detail": exc.detail, "trace": trace},
                status_code=exc.status_code,
            )
        trace.append(f"Qualité : statut={q_out.get('statut')}")
        if q_out.get("statut") == "BLOQUANT":
            return JSONResponse({
                "orchestrateur": "Copilote Actuariel",
                "statut": "BLOQUANT",
                "raison": q_out.get("raison", "données inexploitables"),
                "qualite": q_out,
                "trace": trace,
            })

    # ── Provisionnement ──────────────────────────────────────────────────────
    p_out: Optional[Dict] = None
    if actifs["provisionnement"] and q_out:
        try:
            resp  = await A.provisionnement(q_out)
            p_out = json.loads(resp.body)
        except HTTPException as exc:
            trace.append(f"Provisionnement erreur : {exc.detail}")
            p_out = {"statut": "erreur", "message": str(exc.detail)}
        trace.append(f"Provisionnement : statut={p_out.get('statut')}")

    # ── Scénarios & Stress ───────────────────────────────────────────────────
    s_out: Optional[Dict] = None
    if actifs["stress"] and q_out and p_out:
        try:
            resp  = await A.stress({"question": question,
                                    "qualite": q_out,
                                    "provisionnement": p_out})
            s_out = json.loads(resp.body)
        except HTTPException as exc:
            trace.append(f"Stress erreur : {exc.detail}")
            s_out = {"statut": "erreur", "message": str(exc.detail)}
        trace.append(f"Stress : statut={s_out.get('statut')}")

    # ── RAG réglementaire ────────────────────────────────────────────────────
    rag_out: Optional[Dict] = None
    if actifs["rag"]:
        try:
            resp    = await A.ask({
                "question":  question,
                "k":         5,
                "groq_key":  os.environ.get("RAG_GROQ_KEY"),
                "gemini_key": os.environ.get("RAG_GEMINI_KEY"),
            })
            rag_out = json.loads(resp.body)
        except HTTPException as exc:
            trace.append(f"RAG erreur : {exc.detail}")
            rag_out = {"statut": "erreur", "message": str(exc.detail)}
        except Exception as exc:
            trace.append(f"RAG erreur inattendue : {exc}")
            rag_out = {"statut": "erreur", "message": str(exc)}
        nb_sources = len(rag_out.get("sources_citees") or rag_out.get("sources") or [])
        trace.append(
            f"RAG : status={rag_out.get('status')}  "
            f"sources_citees={nb_sources}  "
            f"mode={rag_out.get('mode','?')}"
        )

    # ── Deep Learning ────────────────────────────────────────────────────────
    # L'agent DL s'exécute en PARALLÈLE du Stress (rapport §5.2).
    # corpus_path : chemin disque vers un CSV multi-assureurs (fourni via le webhook ou la CLI).
    # Si absent, le CSV uploadé est essayé (mode dégradé si mono-assureur).
    dl_out: Optional[Dict] = None
    if actifs["deep_learning"] and q_out and p_out:
        try:
            import base64 as _b64
            dl_payload: Dict[str, Any] = {
                "qualite":         q_out,
                "provisionnement": p_out,
            }
            # Option 1 : corpus_path fourni → lit le fichier multi-assureurs depuis le disque
            if corpus_path and __import__("os").path.isfile(corpus_path):
                with open(corpus_path, "rb") as _cf:
                    dl_payload["csv_base64"] = _b64.b64encode(_cf.read()).decode()
            # Option 2 : fichier uploadé (peut être multi-assureurs)
            elif contenu:
                dl_payload["csv_base64"] = _b64.b64encode(contenu).decode()
            resp  = await A.deep_learning(dl_payload)
            dl_out = json.loads(resp.body)
        except HTTPException as exc:
            trace.append(f"Deep Learning erreur : {exc.detail}")
            dl_out = {"statut": "erreur", "message": str(exc.detail)}
        except Exception as exc:
            trace.append(f"Deep Learning erreur inattendue : {exc}")
            dl_out = {"statut": "erreur", "message": str(exc)}
        trace.append(f"Deep Learning : statut={dl_out.get('statut')}")

    # ── Validation ───────────────────────────────────────────────────────────
    validation = _agent_validation(q_out, p_out, s_out, dl_out)
    trace.append(f"Validation : verdict={validation['verdict']}")

    # ── Reporting ────────────────────────────────────────────────────────────
    resume = _agent_reporting(
        question, actifs, q_out, p_out, s_out, rag_out, validation, dl_out
    )

    return JSONResponse({
        "orchestrateur":   "Copilote Actuariel",
        "statut":          validation["verdict"],
        "question":        question,
        "agents_actives":  actifs,
        "qualite":         q_out,
        "provisionnement": p_out,
        "stress":          s_out,
        "deep_learning":   dl_out,
        "rag":             rag_out,
        "validation":      validation,
        "rapport":         resume,
        "trace":           trace,
    })


@router.get("/sante")
def sante_orch() -> Dict[str, Any]:
    from core.rag_core import _check_deps
    ok_rag, msg_rag = _check_deps()
    return {
        "statut": "ok",
        "agents": [
            "qualite", "provisionnement", "stress",
            "deep_learning", "rag", "validation", "reporting",
        ],
        "rag_mode": "complet" if ok_rag else "stub",
        "rag_info": msg_rag if not ok_rag else f"Base ChromaDB: {os.environ.get('RAG_DB_PATH', '~/copilote_actuariel/base_vectorielle_v2')}",
    }
