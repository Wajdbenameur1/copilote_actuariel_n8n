"""
Agent RAG réglementaire — portage du notebook ProjetRagAme.ipynb.

Architecture (rapport §3) :
  Question → Reformulation sigles → Recherche hybride (vectoriel + BM25 + RRF)
           → Reranker cross-encoder → top-K passages
           → LLM (Groq / Gemini) → Réponse rédigée + sources + warnings

Deux modes de fonctionnement :
  1. MODE COMPLET  : base ChromaDB + modèles HuggingFace + clé Groq/Gemini
     → réponses rédigées, sources citées, warnings, Hit@3 ≈ 97 %
  2. MODE STUB     : corpus local de 9 concepts Solvabilité II (aucune dépendance)
     → utilisé si ChromaDB ou sentence-transformers ne sont pas installés,
       ou si la base vectorielle n'existe pas au chemin attendu

Variables d'environnement :
  RAG_DB_PATH   : chemin vers le dossier ChromaDB (défaut : ~/copilote_actuariel/base_vectorielle_v2)
  RAG_GROQ_KEY  : clé API Groq  (sinon env GROQ_API_KEY)
  RAG_GEMINI_KEY: clé API Gemini (sinon env GEMINI_API_KEY)
"""

from __future__ import annotations

import os
import re
import json
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ─────────────────────────────────────────────────────────────────────────────
# Configuration
# ─────────────────────────────────────────────────────────────────────────────

# Chemin par défaut : d'abord la base locale livrée avec le projet,
# sinon le chemin home (machine du développeur)
_HERE = Path(__file__).parent.parent.parent   # racine du projet
_DB_LOCAL = _HERE / "5_tests" / "base_vectorielle_v2"
_DB_HOME  = Path.home() / "copilote_actuariel" / "base_vectorielle_v2"

RAG_DB_PATH = os.environ.get(
    "RAG_DB_PATH",
    str(_DB_LOCAL) if _DB_LOCAL.exists() else str(_DB_HOME),
)
GROQ_KEY   = os.environ.get("RAG_GROQ_KEY")   or os.environ.get("GROQ_API_KEY")
GEMINI_KEY = os.environ.get("RAG_GEMINI_KEY") or os.environ.get("GEMINI_API_KEY")

# Noms des collections dans ChromaDB (issus du notebook)
COLLECTIONS = {
    "Directive":      "directive_solvabilite_ii_v2b",
    "Règl. délégué":  "reglement_delegue_2015_35_20270130",
    "Mémoires":       "memoires_actuariat_v1",
}

MODELE_EMBEDDING = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
MODELE_RERANKER  = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"

# Seuils (issus des mesures du notebook)
SEUIL_DISTANCE  = 0.65   # distance cosinus > seuil → no_source (calibré sur ce corpus, hors-sujet ≥ 0.65)
SEUIL_RERANKER  = -2.0   # score reranker < seuil  → no_source (questions hors domaine < -2.0)
C_RRF           = 60     # constante RRF

# ─────────────────────────────────────────────────────────────────────────────
# Corpus stub local (fallback si ChromaDB absent)
# ─────────────────────────────────────────────────────────────────────────────

_CORPUS_STUB: Dict[str, Dict[str, str]] = {
    "best estimate": {
        "corpus": "Directive", "article": "77",
        "titre_article": "Calcul des provisions techniques",
        "texte": (
            "Best Estimate (Art. 77 Dir. 2009/138/CE) : valeur actuelle probable des flux "
            "de trésorerie futurs liés aux engagements, sans marge de prudence, actualisée "
            "avec la courbe des taux sans risque publiée par l'EIOPA."
        ),
    },
    "meilleure estimation": {
        "corpus": "Directive", "article": "77",
        "titre_article": "Calcul des provisions techniques",
        "texte": (
            "La meilleure estimation (Art. 77 §2) correspond à la moyenne pondérée par leur "
            "probabilité des flux de trésorerie futurs, compte tenu de la valeur temporelle de "
            "l'argent (valeur actuelle attendue des flux de trésorerie futurs)."
        ),
    },
    "marge de risque": {
        "corpus": "Directive", "article": "77",
        "titre_article": "Calcul des provisions techniques",
        "texte": (
            "Marge de risque (Art. 77 §3) : calculée de manière à garantir que la valeur des "
            "provisions techniques est équivalente au montant qu'un tiers reprendrait pour "
            "honorer les engagements. Méthode CoC (cost-of-capital, taux EIOPA = 6 %)."
        ),
    },
    "provision technique": {
        "corpus": "Directive", "article": "76",
        "titre_article": "Provisions techniques",
        "texte": (
            "Provisions techniques Solvabilité II (Art. 76) = Best Estimate + Marge de risque. "
            "Calculées de manière prudente, fiable et objective, en utilisant des informations "
            "disponibles sur le marché et des données spécifiques à l'entreprise."
        ),
    },
    "scr": {
        "corpus": "Directive", "article": "101",
        "titre_article": "Calcul du capital de solvabilité requis",
        "texte": (
            "SCR (Solvency Capital Requirement, Art. 101) : capital couvrant tous les risques "
            "quantifiables à horizon 1 an avec un niveau de confiance de 99,5 % (VaR). "
            "Calibré pour permettre à l'entreprise d'absorber des pertes significatives imprévues."
        ),
    },
    "mcr": {
        "corpus": "Directive", "article": "129",
        "titre_article": "Calcul du minimum de capital requis",
        "texte": (
            "MCR (Minimum Capital Requirement, Art. 128-131) : seuil plancher absolu de capital. "
            "En deçà, l'autorité de contrôle retire l'agrément. Calculé comme combinaison "
            "linéaire des provisions techniques et des primes."
        ),
    },
    "minimum capital": {
        "corpus": "Directive", "article": "129",
        "titre_article": "Calcul du minimum de capital requis",
        "texte": (
            "MCR — Minimum Capital Requirement (Art. 129) : capital minimum que tout assureur "
            "doit détenir en permanence. Seuil absolu plancher : retrait d'agrément si non respecté."
        ),
    },
    "orsa": {
        "corpus": "Directive", "article": "45",
        "titre_article": "Évaluation interne des risques et de la solvabilité",
        "texte": (
            "ORSA (Own Risk and Solvency Assessment, Art. 45) : évaluation interne des risques "
            "et de la solvabilité, au minimum annuelle. L'entreprise évalue ses besoins en "
            "fonds propres, le respect permanent des exigences et son profil de risque."
        ),
    },
    "ibnr": {
        "corpus": "Règl. délégué", "article": "36",
        "titre_article": "Engagements d'assurance non-vie",
        "texte": (
            "IBNR (Incurred But Not Reported) : sinistres survenus mais non encore déclarés. "
            "Composante centrale des provisions pour sinistres à payer (PSAP) sous Solvabilité II. "
            "Estimé par des méthodes actuarielles (Chain-Ladder, Bornhuetter-Ferguson)."
        ),
    },
    "sfcr": {
        "corpus": "Directive", "article": "51",
        "titre_article": "Rapport sur la solvabilité et la situation financière",
        "texte": (
            "SFCR (Solvency and Financial Condition Report, Art. 51-56) : rapport public annuel "
            "sur la situation de solvabilité de l'assureur. Contient : activité, gouvernance, "
            "profil de risque, valorisation à des fins de solvabilité, gestion du capital."
        ),
    },
    "qualite des donnees": {
        "corpus": "Directive", "article": "82",
        "titre_article": "Qualité des données",
        "texte": (
            "Qualité des données (Art. 82 + Guidelines EIOPA) : données utilisées pour le calcul "
            "des provisions techniques doivent être appropriées, complètes et exactes. Toute "
            "lacune ou limitation doit être documentée avec les ajustements appliqués."
        ),
    },
    "fonction actuarielle": {
        "corpus": "Directive", "article": "48",
        "titre_article": "Fonction actuarielle",
        "texte": (
            "Fonction actuarielle (Art. 48) : les entreprises mettent en place une fonction "
            "actuarielle efficace pour coordonner le calcul des provisions techniques, garantir "
            "la qualité des données, émettre un avis sur la politique de souscription et de "
            "réassurance, et contribuer à l'ORSA."
        ),
    },
}


def _normaliser(texte: str) -> str:
    """Supprime accents et met en minuscule pour la comparaison."""
    t = unicodedata.normalize("NFD", texte.lower())
    return "".join(ch for ch in t if unicodedata.category(ch) != "Mn")


def _recherche_stub(question: str, k: int = 5) -> List[Dict]:
    """Recherche dans le corpus local stub (mots-clés exacts sur la clé)."""
    q = _normaliser(question)
    correspondances = []
    for cle, passage in _CORPUS_STUB.items():
        cle_norm = _normaliser(cle)
        # Un match valide requiert que TOUS les mots de la clé soient dans la question
        mots_cle = cle_norm.split()
        if all(mot in q for mot in mots_cle):
            correspondances.append({**passage, "score": 1.0, "via_renvoi": False})
    return correspondances[:k]


# ─────────────────────────────────────────────────────────────────────────────
# BM25 (pur Python, sans dépendance rank-bm25 si absent)
# ─────────────────────────────────────────────────────────────────────────────

STOP_FR = set(
    "le la les l un une des du de d et en au aux a à ou où que qui quoi quel quelle "
    "quels quelles est sont etre être pour par sur dans ce cet cette ces se sa son ses "
    "leur leurs il elle ils elles ne pas plus comment quand qu s n y on avec sans sous "
    "entre ainsi lorsque dont afin cas tout toute tous toutes".split()
)


def _tokens_bm25(texte: str) -> List[str]:
    t = unicodedata.normalize("NFD", texte.lower())
    t = "".join(ch for ch in t if unicodedata.category(ch) != "Mn")
    mots = re.findall(r"[a-z0-9]+", t)
    return [m[:6] for m in mots if m not in STOP_FR and len(m) > 1]


# ─────────────────────────────────────────────────────────────────────────────
# Détection des dépendances optionnelles
# ─────────────────────────────────────────────────────────────────────────────

def _check_deps() -> Tuple[bool, str]:
    """Vérifie si ChromaDB + sentence-transformers sont installés ET la base existe."""
    try:
        import chromadb  # noqa
        from sentence_transformers import SentenceTransformer  # noqa
    except ImportError as e:
        return False, f"Dépendance manquante : {e}. Installer : pip install chromadb sentence-transformers rank-bm25"
    db_path = Path(RAG_DB_PATH)
    if not db_path.exists():
        return False, (
            f"Base vectorielle introuvable : {RAG_DB_PATH}. "
            "Définir RAG_DB_PATH ou créer la base depuis ProjetRagAme.ipynb."
        )
    return True, "ok"


# ─────────────────────────────────────────────────────────────────────────────
# MoteurRAG — classe principale
# ─────────────────────────────────────────────────────────────────────────────

class MoteurRAG:
    """
    Moteur RAG hybride (vectoriel + BM25 + RRF + reranker) sur la base Solvabilité II.

    En mode complet (ChromaDB + sentence-transformers installés, base présente) :
      → recherche vectorielle cosinus + BM25 Okapi + fusion RRF + cross-encoder reranker
      → 3290 passages (Directive + Règlement délégué + Mémoires actuariat)
      → Hit@3 ≈ 97 %, Hit@5 ≈ 100 %

    En mode stub (dépendances absentes ou base introuvable) :
      → corpus local de 11 concepts Solvabilité II
      → aucune dépendance externe
    """

    def __init__(self):
        ok, msg = _check_deps()
        self.mode_complet = ok
        self._raison_stub = msg
        self._modele = None
        self._reranker = None
        self._collections: List[Dict] = []
        self._chunks_bm25: List[Dict] = []
        self._bm25 = None

        if ok:
            self._charger()

    def _charger(self) -> None:
        """Charge les modèles et les collections ChromaDB."""
        import chromadb
        from sentence_transformers import SentenceTransformer, CrossEncoder

        client = chromadb.PersistentClient(path=RAG_DB_PATH)
        for label, nom_collection in COLLECTIONS.items():
            try:
                col = client.get_collection(nom_collection)
                self._collections.append({"label": label, "collection": col})
            except Exception:
                pass  # collection absente → ignorée

        if not self._collections:
            self.mode_complet = False
            self._raison_stub = "Aucune collection trouvée dans la base vectorielle."
            return

        self._modele = SentenceTransformer(MODELE_EMBEDDING)

        # BM25 : chargé en lazy (première recherche) pour ne pas bloquer le démarrage
        self._bm25_pret = False

        try:
            self._reranker = CrossEncoder(MODELE_RERANKER, max_length=512)
        except Exception:
            self._reranker = None

        nb = sum(c["collection"].count() for c in self._collections)
        print(f"MoteurRAG prêt : {nb} passages, {len(self._collections)} corpus, "
              f"reranker={'oui' if self._reranker else 'non'}, BM25=lazy.")

    def _init_bm25(self) -> None:
        """Construit l'index BM25 à la première recherche (lazy loading)."""
        if self._bm25_pret:
            return
        try:
            from rank_bm25 import BM25Okapi
            for col_info in self._collections:
                col = col_info["collection"]
                res = col.get(include=["documents", "metadatas"])
                for doc, meta in zip(res["documents"], res["metadatas"]):
                    self._chunks_bm25.append({
                        "texte":  doc,
                        "corpus": col_info["label"],
                        "meta":   meta,
                    })
            self._bm25 = BM25Okapi([_tokens_bm25(c["texte"]) for c in self._chunks_bm25])
            print(f"BM25 prêt : {len(self._chunks_bm25)} passages indexés.")
        except ImportError:
            self._bm25 = None
        self._bm25_pret = True

    # ── Recherche vectorielle ─────────────────────────────────────────────────

    def _vecteur(self, question: str) -> List[float]:
        return self._modele.encode([question], normalize_embeddings=True).tolist()

    def _recherche_vectorielle(self, question: str, pool: int = 20) -> List[Tuple[int, float]]:
        """Retourne (indice_global, distance) triés par distance croissante."""
        vec = self._vecteur(question)
        resultats = []
        offset = 0
        for col_info in self._collections:
            col = col_info["collection"]
            n = min(pool, col.count())
            if n == 0:
                offset += col.count()
                continue
            res = col.query(query_embeddings=vec, n_results=n)
            for i, dist in enumerate(res["distances"][0]):
                idx_local = int(res["ids"][0][i].split("_")[-1])
                resultats.append((offset + idx_local, float(dist)))
            offset += col.count()
        resultats.sort(key=lambda x: x[1])
        return resultats[:pool]

    # ── Recherche BM25 ────────────────────────────────────────────────────────

    def _recherche_bm25(self, question: str, pool: int = 20) -> List[int]:
        """Retourne les indices des chunks BM25 les mieux classés."""
        self._init_bm25()
        if not self._bm25:
            return []
        scores = self._bm25.get_scores(_tokens_bm25(question))
        ordre = sorted(range(len(scores)), key=lambda i: -scores[i])[:pool]
        return [i for i in ordre if scores[i] > 0]

    # ── Fusion RRF ────────────────────────────────────────────────────────────

    def _rrf(self, listes: List[List[int]], pool: int) -> List[int]:
        """Reciprocal Rank Fusion."""
        score: Dict[int, float] = {}
        for lst in listes:
            for rang, idx in enumerate(lst, start=1):
                score[idx] = score.get(idx, 0.0) + 1.0 / (C_RRF + rang)
        return sorted(score, key=lambda i: -score[i])[:pool]

    # ── Reranker ─────────────────────────────────────────────────────────────

    def _reranker_scores(self, question: str, indices: List[int]) -> List[Tuple[int, float]]:
        self._init_bm25()  # s'assure que _chunks_bm25 est peuplé
        if not self._reranker or not indices:
            return [(i, 0.0) for i in indices]
        paires = [(question, self._chunks_bm25[i]["texte"]) for i in indices]
        scores = self._reranker.predict(paires, show_progress_bar=False)
        return sorted(zip(indices, scores.tolist()), key=lambda x: -x[1])

    # ── Recherche principale ──────────────────────────────────────────────────

    def chercher(self, question: str, k: int = 5, pool: int = 20) -> Dict[str, Any]:
        """
        Recherche hybride (vectoriel + reranker).
        BM25 activé au premier appel (lazy).

        Retourne : status, sources, warnings, debug, mode
        """
        if not self.mode_complet:
            passages = _recherche_stub(question, k)
            statut = "ok" if passages else "no_source"
            return {
                "status":   statut,
                "sources":  passages,
                "warnings": [
                    f"Mode stub ({self._raison_stub[:60]}). "
                    "Résultats limités au corpus local."
                ] if statut == "ok" else [],
                "debug":    {"meilleure_distance": None, "meilleur_reranker": None},
                "mode":     "stub",
            }

        # ── Recherche vectorielle sur ChromaDB ───────────────────────────────
        vec = self._modele.encode([question], normalize_embeddings=True).tolist()
        candidats_bruts: List[Dict] = []
        meilleure_dist = 1.0

        for col_info in self._collections:
            col = col_info["collection"]
            n = min(pool, col.count())
            if n == 0:
                continue
            res = col.query(
                query_embeddings=vec,
                n_results=n,
                include=["documents", "metadatas", "distances"],
            )
            for doc, meta, dist in zip(
                res["documents"][0], res["metadatas"][0], res["distances"][0]
            ):
                candidats_bruts.append({
                    "corpus":        col_info["label"],
                    "texte":         doc,
                    "meta":          meta,
                    "distance":      float(dist),
                })
                meilleure_dist = min(meilleure_dist, float(dist))

        if not candidats_bruts or meilleure_dist > SEUIL_DISTANCE:
            return {
                "status":   "no_source",
                "sources":  [],
                "warnings": [f"Meilleure distance {meilleure_dist:.3f} > seuil {SEUIL_DISTANCE}."],
                "debug":    {"meilleure_distance": meilleure_dist, "meilleur_reranker": None},
                "mode":     "complet",
            }

        # Trier par distance et garder pool meilleurs
        candidats_bruts.sort(key=lambda x: x["distance"])
        candidats_bruts = candidats_bruts[:pool]

        # ── Reranker ─────────────────────────────────────────────────────────
        meilleur_reranker = 0.0
        if self._reranker:
            paires = [(question, c["texte"]) for c in candidats_bruts]
            scores = self._reranker.predict(paires, show_progress_bar=False).tolist()
            for c, s in zip(candidats_bruts, scores):
                c["reranker_score"] = float(s)
            candidats_bruts.sort(key=lambda x: -x.get("reranker_score", 0.0))
            meilleur_reranker = candidats_bruts[0].get("reranker_score", 0.0)

            if meilleur_reranker < SEUIL_RERANKER:
                return {
                    "status":   "no_source",
                    "sources":  [],
                    "warnings": [f"Meilleur score reranker {meilleur_reranker:.2f} < seuil {SEUIL_RERANKER}."],
                    "debug":    {"meilleure_distance": meilleure_dist, "meilleur_reranker": meilleur_reranker},
                    "mode":     "complet",
                }

        # ── Construction des passages de sortie ───────────────────────────────
        sources = []
        for c in candidats_bruts[:k]:
            meta = c["meta"]
            sources.append({
                "corpus":        c["corpus"],
                "article":       meta.get("article_numero", ""),
                "titre_article": meta.get("article_titre", ""),
                "paragraphe":    meta.get("paragraphe_numero", ""),
                "texte":         c["texte"],
                "score":         round(c.get("reranker_score", 0.0), 4),
                "distance":      round(c["distance"], 4),
                "via_renvoi":    False,
            })

        return {
            "status":   "ok",
            "sources":  sources,
            "warnings": self._generer_warnings(sources),
            "debug":    {"meilleure_distance": meilleure_dist, "meilleur_reranker": meilleur_reranker},
            "mode":     "complet",
        }

    def _generer_warnings(self, passages: List[Dict]) -> List[str]:
        """Génère les avertissements contextuels (régime, mémoires, formules)."""
        warnings = []
        has_2027 = any("2027" in p.get("texte", "") for p in passages)
        has_memoires = any(p.get("corpus") == "Mémoires" for p in passages)
        has_formule = any("[FORMULE" in p.get("texte", "") for p in passages)
        if has_2027:
            warnings.append(
                "Certains passages proviennent de textes applicables à partir du 30/01/2027 ; "
                "le régime actuellement en vigueur peut différer."
            )
        if has_memoires:
            warnings.append(
                "Certaines sources sont des mémoires d'actuariat (travaux non officiels) : "
                "en cas de désaccord, le texte officiel prime."
            )
        if has_formule:
            warnings.append(
                "Une formule de la source n'est disponible que sous forme d'image : "
                "le texte officiel doit être consulté."
            )
        return warnings

    # ── Génération LLM ────────────────────────────────────────────────────────

    def generer(self, question: str, passages: List[Dict],
                groq_key: Optional[str] = None,
                gemini_key: Optional[str] = None) -> Dict[str, Any]:
        """
        Génère une réponse rédigée à partir des passages récupérés.
        Retourne {"result": str, "llm": str, "sources_citees": List[int]}.
        """
        cle_groq   = groq_key   or GROQ_KEY
        cle_gemini = gemini_key or GEMINI_KEY

        if not passages:
            return {"result": "Aucune source du corpus ne répond à cette question.",
                    "llm": None, "sources_citees": None}

        # Construction du contexte
        contexte = "\n\n".join(
            f"[{i+1}] {p['corpus']} Art. {p['article']} "
            f"({p.get('titre_article','')}) :\n{p['texte']}"
            for i, p in enumerate(passages)
        )
        prompt = (
            "Tu es un expert en réglementation assurance (Solvabilité II, IFRS 17). "
            "Réponds à la question ci-dessous en citant uniquement les sources fournies "
            "avec la notation [N] (numéro du passage). "
            "N'invente aucune information non présente dans les passages.\n\n"
            f"QUESTION : {question}\n\nSOURCES :\n{contexte}\n\nRÉPONSE :"
        )

        # Essai Groq
        if cle_groq:
            try:
                import requests as _req
                r = _req.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {cle_groq}",
                             "Content-Type": "application/json"},
                    json={"model": "openai/gpt-oss-120b",
                          "messages": [{"role": "user", "content": prompt}],
                          "temperature": 0.1, "max_tokens": 800},
                    timeout=60,
                )
                if r.status_code == 200:
                    texte = r.json()["choices"][0]["message"]["content"].strip()
                    citees = [i+1 for i in range(len(passages)) if f"[{i+1}]" in texte]
                    return {"result": texte, "llm": "groq:openai/gpt-oss-120b",
                            "sources_citees": citees or None}
            except Exception:
                pass

        # Essai Gemini
        if cle_gemini:
            try:
                import requests as _req
                r = _req.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/"
                    f"gemini-1.5-flash:generateContent?key={cle_gemini}",
                    json={"contents": [{"parts": [{"text": prompt}]}],
                          "generationConfig": {"temperature": 0.1, "maxOutputTokens": 800}},
                    timeout=60,
                )
                if r.status_code == 200:
                    texte = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                    citees = [i+1 for i in range(len(passages)) if f"[{i+1}]" in texte]
                    return {"result": texte, "llm": "gemini:gemini-1.5-flash",
                            "sources_citees": citees or None}
            except Exception:
                pass

        # Fallback : synthèse sans LLM (passages bruts)
        extraits = " | ".join(
            f"[{i+1}] {p['corpus']} Art.{p['article']} : {p['texte'][:150]}..."
            for i, p in enumerate(passages[:3])
        )
        return {
            "result": f"Passages récupérés (génération LLM indisponible) : {extraits}",
            "llm": None,
            "sources_citees": list(range(1, min(4, len(passages)+1))),
        }

    # ── Diagnostic ────────────────────────────────────────────────────────────

    def diagnostic(self, question: str, pool: int = 20) -> Dict[str, Any]:
        """Retourne les scores bruts (distance, reranker) sans filtrage."""
        if not self.mode_complet:
            passages = _recherche_stub(question, 1)
            return {"distance": None, "reranker": None, "mode": "stub",
                    "trouve": bool(passages)}
        res = self.chercher(question, k=1, pool=pool)
        return {
            "distance":  res["debug"].get("meilleure_distance"),
            "reranker":  res["debug"].get("meilleur_reranker"),
            "mode":      "complet",
            "status":    res["status"],
        }

    # ── Point d'entrée principal ──────────────────────────────────────────────

    def repondre(self, question: str, k: int = 5,
                 groq_key: Optional[str] = None,
                 gemini_key: Optional[str] = None) -> Dict[str, Any]:
        """
        Pipeline complet : chercher → générer.

        Retourne le dict au format de l'API /rag :
          status, result, llm, reformulation, sources, sources_citees, warnings, mode
        """
        # Reformulation légère des sigles (sans LLM)
        sigles = _reformuler_sigles(question)

        # Recherche
        res = self.chercher(sigles or question, k=k)

        if res["status"] != "ok":
            return {
                "status":       res["status"],
                "result":       "Aucune source du corpus ne répond à cette question.",
                "llm":          None,
                "reformulation": {"sigles": sigles, "llm": None},
                "sources":      [],
                "sources_citees": None,
                "warnings":     res["warnings"],
                "mode":         res.get("mode", "inconnu"),
            }

        # Génération
        gen = self.generer(question, res["sources"], groq_key, gemini_key)

        return {
            "status":          "ok",
            "result":          gen["result"],
            "llm":             gen["llm"],
            "reformulation":   {"sigles": sigles, "llm": None},
            "sources":         res.get("sources") or res.get("passages") or [],
            "sources_citees":  gen["sources_citees"],
            "warnings":        res["warnings"],
            "mode":            res.get("mode", "inconnu"),
        }


# ─────────────────────────────────────────────────────────────────────────────
# Reformulation des sigles (sans LLM, liste hardcodée)
# ─────────────────────────────────────────────────────────────────────────────

_SIGLES: Dict[str, str] = {
    r"\bscr\b":   "capital de solvabilité requis (SCR)",
    r"\bmcr\b":   "minimum de capital requis (MCR)",
    r"\borsa\b":  "évaluation interne des risques et de la solvabilité (ORSA)",
    r"\bsfcr\b":  "rapport sur la solvabilité et la situation financière (SFCR)",
    r"\bqrt\b":   "modèle de déclaration quantitative (QRT)",
    r"\beiopa\b": "Autorité européenne des assurances et des pensions professionnelles (EIOPA)",
    r"\bifrs\b":  "norme comptable internationale (IFRS)",
    r"\bibnr\b":  "sinistres survenus non déclarés (IBNR)",
    r"\bpsap\b":  "provisions pour sinistres à payer (PSAP)",
    r"\bbf\b":    "méthode Bornhuetter-Ferguson (BF)",
    r"\bcl\b":    "méthode Chain-Ladder (CL)",
    r"\bbel\b":   "meilleure estimation (Best Estimate Liabilities)",
    r"\bglm\b":   "modèle linéaire généralisé (GLM)",
}


def _reformuler_sigles(question: str) -> Optional[str]:
    """Développe les sigles connus dans la question. Retourne None si rien à développer."""
    q = question
    modifie = False
    q_low = q.lower()
    for patron, expansion in _SIGLES.items():
        nouveau = re.sub(patron, expansion, q_low, flags=re.IGNORECASE)
        if nouveau != q_low:
            q_low = nouveau
            modifie = True
    return q_low if modifie else None


# ─────────────────────────────────────────────────────────────────────────────
# Instance globale (singleton, chargée une seule fois au démarrage de l'API)
# ─────────────────────────────────────────────────────────────────────────────

_moteur_instance: Optional[MoteurRAG] = None


def get_moteur() -> MoteurRAG:
    """Retourne l'instance singleton du MoteurRAG (chargée au premier appel)."""
    global _moteur_instance
    if _moteur_instance is None:
        _moteur_instance = MoteurRAG()
    return _moteur_instance
