"""
Agent Deep Learning — code extrait du notebook agent_deep_learning_v3_vf.ipynb.

Modèle : ensemble de 5 MLP (scikit-learn) entraîné sur un corpus multi-assureurs.
Il prédit les log-facteurs de développement comme ÉCART à une référence (facteur propre
ou facteur de marché), puis projette récursivement jusqu'à l'ultime.

Dépendances : numpy, pandas, scikit-learn (MLPRegressor, Ridge, StandardScaler).
Aucune dépendance à TensorFlow/PyTorch/Keras.

Intégration (rapport §5.2) :
  Agent Qualité ──► triangle propre ──► Agent Provisionnement (CL/BF/Mack)
                                  └───► AGENT DEEP LEARNING (estimation alternative + alertes)
                                                           └─► Agent Validation ─► Reporting
"""

from __future__ import annotations

import os, warnings
import numpy as np
import pandas as pd

for v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ[v] = "1"
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

warnings.filterwarnings("ignore")

from sklearn.neural_network import MLPRegressor
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

# ---------------------------------------------------------------------------
# Configuration par défaut (peut être surchargée à l'instanciation)
# ---------------------------------------------------------------------------

CONFIG_DEFAUT = {
    "UNITE":                     "milliers USD",
    "ANNEE_PREMIERE_SURVENANCE": 1998,
    "N_ORIGINES":                10,
    "MIN_LIGNES_VALIDES":        5,
    "K_PLIS":                    5,
    "N_MODELES":                 5,
    "GRAINE":                    42,
    "LOG_FACTEUR_MIN":           -0.3,
    "LOG_FACTEUR_MAX":            1.5,
    "LOG_TAILLE_MIN":            -4.0,
    "LOG_TAILLE_MAX":             1.0,
    "AGE_MAX_CORRECTION":         2,
    "N_REPETITIONS_CV":           3,
}

SEUILS_DEFAUT = {
    "MIN_TRIANGLES_ENTRAINEMENT": 30,
    "MIN_ANNEES_CIBLE":            5,
    "GAIN_MIN_BACKTEST":           0.05,
    "BIAIS_ALERTE":                0.10,
    "ECART_ALERTE_IBNR":           0.15,
    "DISPERSION_ALERTE":           0.25,
    "COHERENCE_AGENTS":            0.01,
}


# ---------------------------------------------------------------------------
# 1. Construction du corpus depuis un DataFrame CSV
# ---------------------------------------------------------------------------

def tronquer(tri: np.ndarray, cal_max: int) -> np.ndarray:
    """Garde les cellules d'année calendaire i+j <= cal_max."""
    i, j = np.indices(tri.shape)
    return np.where(i + j <= cal_max, tri, np.nan)


def charger_corpus(df: pd.DataFrame, cfg: dict) -> list:
    """Un dict par assureur : id, assureur, tri (triangle), full, prime, lignes_ok, avec_reel, eligible."""
    N_OR = cfg["N_ORIGINES"]
    ANNEE0 = cfg["ANNEE_PREMIERE_SURVENANCE"]
    requis = ["GRCODE", "GRNAME", "AccidentYear", "DevelopmentLag", "CumPaidLoss", "EarnedPremNet"]
    manque = [c for c in requis if c not in df.columns]
    if manque:
        raise ValueError(f"Colonnes absentes du fichier : {manque}")
    corpus = []
    for code_ass, g in df.groupby("GRCODE"):
        ai = g["AccidentYear"].values - ANNEE0
        aj = g["DevelopmentLag"].values - 1
        ok = (ai >= 0) & (ai < N_OR) & (aj >= 0) & (aj < N_OR)
        full = np.full((N_OR, N_OR), np.nan)
        full[ai[ok], aj[ok]] = g["CumPaidLoss"].values[ok]
        prime = np.full(N_OR, np.nan)
        prime[ai[ok]] = g["EarnedPremNet"].values[ok]
        tri = tronquer(full, N_OR - 1)
        lignes_ok = np.array([
            bool(prime[a] > 0)
            and bool(np.all(np.isfinite(tri[a, :N_OR - a])) and np.all(tri[a, :N_OR - a] > 0))
            for a in range(N_OR)
        ])
        avec_reel = np.array([
            bool(lignes_ok[a] and np.isfinite(full[a, N_OR - 1]) and full[a, N_OR - 1] > 0)
            for a in range(N_OR)
        ])
        corpus.append({
            "id": int(code_ass), "assureur": str(g["GRNAME"].iloc[0]),
            "tri": tri, "full": full, "prime": prime,
            "lignes_ok": lignes_ok, "avec_reel": avec_reel,
            "eligible": int(lignes_ok.sum()) >= cfg["MIN_LIGNES_VALIDES"],
        })
    return corpus


def choisir_cible(corpus: list, grcode: int, cfg: dict) -> dict:
    """Retourne le dict du GRCODE demandé, ou repli sur le plus grand triangle complet."""
    for e in corpus:
        if e["id"] == grcode:
            return e
    complets = [e for e in corpus if e["lignes_ok"].all() and e["avec_reel"].all()]
    if not complets:
        raise ValueError(f"GRCODE {grcode} introuvable et aucun triangle complet disponible.")
    return max(complets, key=lambda e: float(np.nansum(e["prime"])))


# ---------------------------------------------------------------------------
# 2. Chain-Ladder interne (indépendant de l'Agent Provisionnement)
# ---------------------------------------------------------------------------

def facteurs_chain_ladder(tri: np.ndarray) -> np.ndarray:
    """Facteurs pondérés par volume (une valeur par âge j, de 0 à N_OR-2)."""
    N = tri.shape[0]
    f = np.full(N - 1, np.nan)
    for j in range(N - 1):
        num = sum(tri[i, j + 1] for i in range(N - 1 - j) if np.isfinite(tri[i, j + 1]) and np.isfinite(tri[i, j]) and tri[i, j] > 0)
        den = sum(tri[i, j]     for i in range(N - 1 - j) if np.isfinite(tri[i, j + 1]) and np.isfinite(tri[i, j]) and tri[i, j] > 0)
        f[j] = num / den if den > 0 else 1.0
    return f


def chain_ladder(tri: np.ndarray) -> pd.DataFrame:
    """IBNR par année de survenance via Chain-Ladder classique."""
    N = tri.shape[0]
    f = facteurs_chain_ladder(tri)
    rows = []
    for i in range(N):
        obs = [j for j in range(N) if np.isfinite(tri[i, j])]
        if not obs:
            rows.append({"ibnr": np.nan, "ultime": np.nan, "dernier_connu": np.nan})
            continue
        j_last = max(obs)
        c = tri[i, j_last]
        for j in range(j_last, N - 1):
            c *= f[j]
        rows.append({"ibnr": max(c - tri[i, j_last], 0.0), "ultime": c, "dernier_connu": tri[i, j_last]})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 3. Ingénierie de variables
# ---------------------------------------------------------------------------

def facteur_propre(tri: np.ndarray, i: int, j: int) -> float | None:
    """Facteur propre de l'assureur à l'âge j, sans la ligne i (anti-fuite)."""
    num = sum(tri[ii, j + 1] for ii in range(tri.shape[0] - 1 - j) if ii != i
              and np.isfinite(tri[ii, j + 1]) and np.isfinite(tri[ii, j]) and tri[ii, j] > 0)
    den = sum(tri[ii, j]     for ii in range(tri.shape[0] - 1 - j) if ii != i
              and np.isfinite(tri[ii, j + 1]) and np.isfinite(tri[ii, j]) and tri[ii, j] > 0)
    return np.log(num / den) if den > 0 and num > 0 else None


def historique(ligne: np.ndarray, j_last: int, cfg: dict | None = None) -> list | None:
    """Historique des log-facteurs [0..j_last-1] pour la ligne."""
    LO = (cfg or CONFIG_DEFAUT)["LOG_FACTEUR_MIN"]
    HI = (cfg or CONFIG_DEFAUT)["LOG_FACTEUR_MAX"]
    hist = []
    for j in range(j_last):
        if not (np.isfinite(ligne[j]) and np.isfinite(ligne[j + 1]) and ligne[j] > 0):
            return None
        hist.append(float(np.clip(np.log(ligne[j + 1] / ligne[j]), LO, HI)))
    return hist


def vecteur_features(j: int, cumul: float, prime: float, hist: list,
                     fp: float | None, cfg: dict | None = None) -> np.ndarray:
    """
    15 variables :
      - one-hot de l'âge j (9 colonnes)
      - log(cumul / prime) borné
      - dernier log-facteur (ou 0)
      - avant-dernier log-facteur (ou 0)
      - somme des facteurs passés
      - log-facteur propre (ou 0)
      - indicateur : facteur propre disponible (0/1)
    """
    cfg = cfg or CONFIG_DEFAUT
    N_LAG = cfg["N_ORIGINES"] - 1
    LO, HI = cfg["LOG_FACTEUR_MIN"], cfg["LOG_FACTEUR_MAX"]
    LT_LO, LT_HI = cfg["LOG_TAILLE_MIN"], cfg["LOG_TAILLE_MAX"]

    one_hot = np.zeros(N_LAG)
    one_hot[j] = 1.0
    taille = float(np.clip(np.log(cumul / prime) if prime > 0 else 0.0, LT_LO, LT_HI))
    dern = float(hist[-1]) if hist else 0.0
    avant = float(hist[-2]) if len(hist) >= 2 else 0.0
    somme = float(sum(hist))
    f_prop = float(fp) if fp is not None else 0.0
    dispo = 1.0 if fp is not None else 0.0
    return np.concatenate([one_hot, [taille, dern, avant, somme, f_prop, dispo]])


# ---------------------------------------------------------------------------
# 4. Entraînement et prédiction
# ---------------------------------------------------------------------------

def construire_exemples(pool: list, cal_max: int, cfg: dict | None = None):
    """X (features), y (log-facteurs), J (âge), A (poids = cumul)."""
    cfg = cfg or CONFIG_DEFAUT
    N_OR, N_LAG = cfg["N_ORIGINES"], cfg["N_ORIGINES"] - 1
    LO, HI = cfg["LOG_FACTEUR_MIN"], cfg["LOG_FACTEUR_MAX"]
    X_lst, y_lst, J_lst, A_lst = [], [], [], []
    for e in pool:
        if not e["eligible"]:
            continue
        tri = tronquer(e["tri"], cal_max)
        for i in range(N_OR):
            if not e["lignes_ok"][i]:
                continue
            for j in range(min(N_LAG, N_OR - 1 - i)):
                if i + j + 1 > cal_max:
                    break
                if not (np.isfinite(tri[i, j]) and np.isfinite(tri[i, j + 1]) and tri[i, j] > 0):
                    continue
                hist = historique(tri[i], j, cfg)
                if hist is None:
                    continue
                y_val = float(np.clip(np.log(tri[i, j + 1] / tri[i, j]), LO, HI))
                fp = facteur_propre(tri, i, j)
                x = vecteur_features(j, tri[i, j], e["prime"][i], hist, fp, cfg)
                X_lst.append(x); y_lst.append(y_val); J_lst.append(j); A_lst.append(tri[i, j])
    return np.array(X_lst), np.array(y_lst), np.array(J_lst), np.array(A_lst)


def entrainer(X: np.ndarray, y: np.ndarray, J: np.ndarray, A: np.ndarray, cfg: dict | None = None) -> dict:
    """Entraîne l'ensemble de MLP + Ridge. Retourne un dict modèle."""
    cfg = cfg or CONFIG_DEFAUT
    N_LAG = cfg["N_ORIGINES"] - 1
    base = np.array([
        float(np.log(np.average(np.exp(y[J == j]), weights=A[J == j]))) if (J == j).any() else 0.0
        for j in range(N_LAG)
    ])
    lo = np.array([float(np.quantile(y[J == j], .01)) if (J == j).any() else 0.0 for j in range(N_LAG)])
    hi = np.array([float(np.quantile(y[J == j], .99)) if (J == j).any() else 0.0 for j in range(N_LAG)])
    ref = np.where(X[:, -1] == 1, X[:, -2], base[J])
    scaler = StandardScaler().fit(X)
    Xs = np.clip(scaler.transform(X), -4, 4)
    r = y - ref
    mlps = [
        MLPRegressor(hidden_layer_sizes=(16, 8), alpha=1e-1, max_iter=500,
                     early_stopping=True, validation_fraction=0.15,
                     n_iter_no_change=20, random_state=cfg["GRAINE"] + s).fit(Xs, r)
        for s in range(cfg["N_MODELES"])
    ]
    return {"scaler": scaler, "mlps": mlps,
            "ridge": Ridge(alpha=10.0).fit(Xs, r),
            "base": base, "lo": lo, "hi": hi}


def predire_facteur(modele: dict, reg, x: np.ndarray, j: int, cfg: dict | None = None) -> float:
    """Log-facteur prévu pour la cellule (x, j) : référence + correction bornée."""
    cfg = cfg or CONFIG_DEFAUT
    AMC = cfg["AGE_MAX_CORRECTION"]
    z = np.clip(modele["scaler"].transform(x[None, :]), -4, 4)
    ref = float(x[-2]) if x[-1] == 1 else float(modele["base"][j])
    corr = float(reg.predict(z)[0]) if j <= AMC else 0.0
    return float(np.clip(ref + corr, modele["lo"][j], modele["hi"][j]))


def projeter(modele: dict, regs: list, tri: np.ndarray, prime: np.ndarray, cfg: dict | None = None):
    """Retourne (dernier_cumul, ultimes) ; ultimes de forme (len(regs), N_OR)."""
    cfg = cfg or CONFIG_DEFAUT
    N_OR, N_LAG = cfg["N_ORIGINES"], cfg["N_ORIGINES"] - 1
    dernier = np.full(N_OR, np.nan)
    ultimes = np.full((len(regs), N_OR), np.nan)
    for i in range(N_OR):
        obs = np.where(np.isfinite(tri[i]))[0]
        if len(obs) == 0 or not (prime[i] > 0):
            continue
        j_last = int(obs.max())
        hist0 = historique(tri[i], j_last, cfg)
        if hist0 is None:
            continue
        dernier[i] = tri[i, j_last]
        for k, reg in enumerate(regs):
            c, hist = dernier[i], list(hist0)
            for j in range(j_last, N_LAG):
                x = vecteur_features(j, c, prime[i], hist, facteur_propre(tri, i, j), cfg)
                y_pred = predire_facteur(modele, reg, x, j, cfg)
                c *= np.exp(y_pred)
                hist.append(y_pred)
            ultimes[k, i] = c
    return dernier, ultimes


# ---------------------------------------------------------------------------
# 5. Évaluation / backtest
# ---------------------------------------------------------------------------

def backtest_ultime(entrees: list, modele: dict, cfg: dict | None = None, rep: int = 0) -> pd.DataFrame:
    cfg = cfg or CONFIG_DEFAUT
    N_OR, ANNEE0 = cfg["N_ORIGINES"], cfg["ANNEE_PREMIERE_SURVENANCE"]
    lignes = []
    for e in entrees:
        cl_df = chain_ladder(e["tri"])
        dernier, ult_mlp = projeter(modele, modele["mlps"], e["tri"], e["prime"], cfg)
        _, ult_rg = projeter(modele, [modele["ridge"]], e["tri"], e["prime"], cfg)
        for i in range(1, N_OR):
            if not e["avec_reel"][i] or not np.isfinite(dernier[i]):
                continue
            reel = e["full"][i, N_OR - 1]
            lignes.append({
                "id": e["id"], "rep": rep, "assureur": e["assureur"],
                "origine": ANNEE0 + i, "dernier_cumul": dernier[i],
                "ultime_reel": reel, "ibnr_reel": reel - dernier[i],
                "ibnr_cl":    float(cl_df["ibnr"].iloc[i]),
                "ibnr_ridge": max(float(ult_rg[0, i]) - dernier[i], 0.0),
                "ibnr_dl":    max(float(ult_mlp[:, i].mean()) - dernier[i], 0.0),
            })
    return pd.DataFrame(lignes)


def validation_croisee_ultime(pool: list, k: int, graine: int,
                               repetitions: int = 1, cfg: dict | None = None) -> pd.DataFrame:
    cfg = cfg or CONFIG_DEFAUT
    N_OR = cfg["N_ORIGINES"]
    testables = [e for e in pool if e["avec_reel"][1:].any()]
    res = []
    graines_init = [42, 7, 100, 11, 200]
    for r in range(repetitions):
        rng = np.random.RandomState(graine + r)
        cfg_r = {**cfg, "GRAINE": graines_init[r % len(graines_init)]}
        ids = np.array([e["id"] for e in testables]); rng.shuffle(ids)
        for p, pli in enumerate(np.array_split(ids, k), start=1):
            test_ids = set(pli.tolist())
            X, y, J, A = construire_exemples([e for e in pool if e["id"] not in test_ids], N_OR - 1, cfg_r)
            modele = entrainer(X, y, J, A, cfg_r)
            res.append(backtest_ultime([e for e in testables if e["id"] in test_ids], modele, cfg_r, rep=r))
    cfg["GRAINE"] = graine
    return pd.concat(res, ignore_index=True) if res else pd.DataFrame()


def backtest_derniere_diagonale(e: dict, modele: dict, cfg: dict | None = None) -> pd.DataFrame:
    cfg = cfg or CONFIG_DEFAUT
    N_OR, ANNEE0 = cfg["N_ORIGINES"], cfg["ANNEE_PREMIERE_SURVENANCE"]
    tri = tronquer(e["tri"], N_OR - 2)
    f_cl = facteurs_chain_ladder(tri)
    lignes = []
    for i in range(1, N_OR - 1):
        jj = N_OR - 1 - i; j = jj - 1
        reel, depart = e["tri"][i, jj], tri[i, j]
        hist = historique(tri[i], j, cfg)
        if (hist is None or not (e["prime"][i] > 0)
                or not (np.isfinite(reel) and reel > 0 and np.isfinite(f_cl[j]))):
            continue
        x = vecteur_features(j, depart, e["prime"][i], hist, facteur_propre(tri, i, j), cfg)
        y_dl = float(np.mean([predire_facteur(modele, m, x, j, cfg) for m in modele["mlps"]]))
        lignes.append({"origine": ANNEE0 + i, "reel": reel,
                       "cl": depart * f_cl[j], "dl": depart * np.exp(y_dl)})
    return pd.DataFrame(lignes)


def resume_ultime(df: pd.DataFrame) -> pd.DataFrame:
    ref = df["ibnr_reel"].abs().sum()
    out = []
    for nom, col in [("Chain-Ladder", "ibnr_cl"),
                     ("Ridge (témoin linéaire)", "ibnr_ridge"),
                     ("Deep Learning (MLP)", "ibnr_dl")]:
        err = df[col] - df["ibnr_reel"]
        out.append({"Méthode": nom,
                    "WAPE réserve %":  100 * err.abs().sum() / ref if ref else np.nan,
                    "Biais %":         100 * err.sum() / ref if ref else np.nan})
    return pd.DataFrame(out).set_index("Méthode")


def resume_diagonale(df: pd.DataFrame) -> pd.DataFrame:
    out = []
    for nom, col in [("Chain-Ladder", "cl"), ("Deep Learning (MLP)", "dl")]:
        err = df[col] - df["reel"]
        out.append({"Méthode": nom,
                    "MAE":  float(err.abs().mean()),
                    "RMSE": float(np.sqrt((err ** 2).mean()))})
    return pd.DataFrame(out).set_index("Méthode")


def taux_victoire(df: pd.DataFrame) -> float:
    d_dl = df.groupby(["id", "rep"]).apply(lambda g: (g["ibnr_dl"] - g["ibnr_reel"]).abs().sum() / g["ibnr_reel"].abs().sum())
    d_cl = df.groupby(["id", "rep"]).apply(lambda g: (g["ibnr_cl"] - g["ibnr_reel"]).abs().sum() / g["ibnr_reel"].abs().sum())
    joined = pd.concat([d_dl, d_cl], axis=1, keys=["dl", "cl"]).dropna()
    return float((joined["dl"] < joined["cl"]).mean()) if len(joined) else 0.0


# ---------------------------------------------------------------------------
# 6. Classe AgentDeepLearning (portage direct depuis le notebook)
# ---------------------------------------------------------------------------

class AgentDeepLearning:
    """
    Agent Deep Learning : estimation alternative de l'IBNR + comparaison à Chain-Ladder.

    Entrées :
      corpus  : list — sortie de charger_corpus() (tous les assureurs du fichier)
      cible   : dict — sortie de choisir_cible()  (l'assureur à prévoir)
      sortie_provisionnement : dict optionnel — sortie de l'Agent Provisionnement
                                                (pour contrôle de cohérence inter-agents)
    Sortie :
      dict JSON — statut ok|indicatif|refuse, IBNR DL, fourchette, backtest, alertes, journal
    """

    def __init__(self, corpus: list, cible: dict,
                 sortie_provisionnement: dict | None = None,
                 cfg: dict | None = None, seuils: dict | None = None):
        self.corpus = corpus
        self.cible  = cible
        self.prov   = sortie_provisionnement
        self.cfg    = {**CONFIG_DEFAUT, **(cfg or {})}
        self.seuils = {**SEUILS_DEFAUT, **(seuils or {})}
        self.statut = "ok"
        self.alertes: list = []
        self.journal: list = []
        self.tables:  dict = {}

    def _log(self, etape: str, message: str) -> None:
        self.journal.append({"etape": etape, "message": message})

    def _refuser(self, raison: str) -> bool:
        self.statut = "refuse"
        self.alertes.append(f"REFUS : {raison}")
        self._log("decider", f"L'agent refuse de calculer. {raison}")
        return False

    # ── 1. OBSERVER ────────────────────────────────────────────────────────
    def observer(self) -> bool:
        c, tri = self.cible, self.cible["tri"]
        N_OR = self.cfg["N_ORIGINES"]
        self._log("observer", f"Cible : {c['assureur']} (GRCODE {c['id']}) | unité {self.cfg['UNITE']}")
        if tri.shape != (N_OR, N_OR):
            return self._refuser(f"Triangle de forme {tri.shape} : seul {N_OR}x{N_OR} accepté.")
        n_annees = int(np.isfinite(tri).any(axis=1).sum())
        if n_annees < self.seuils["MIN_ANNEES_CIBLE"]:
            return self._refuser(f"Seulement {n_annees} années (minimum {self.seuils['MIN_ANNEES_CIBLE']}).")
        if not self.cible["lignes_ok"].all():
            mauvaises = [self.cfg["ANNEE_PREMIERE_SURVENANCE"] + i
                         for i in range(N_OR) if not self.cible["lignes_ok"][i]]
            return self._refuser(
                f"Années inutilisables (valeur manquante, paiement ≤ 0 ou prime ≤ 0) : {mauvaises}. "
                "À traiter par l'Agent Qualité avant tout calcul."
            )
        self.pool = [e for e in self.corpus
                     if e["eligible"] and e["id"] != self.cible["id"]]
        self._log("observer", f"{len(self.pool)} triangles d'entraînement (autres assureurs).")
        if len(self.pool) < self.seuils["MIN_TRIANGLES_ENTRAINEMENT"]:
            return self._refuser(
                f"Seulement {len(self.pool)} triangles d'entraînement "
                f"(minimum {self.seuils['MIN_TRIANGLES_ENTRAINEMENT']})."
            )
        return True

    # ── 2. AGIR ────────────────────────────────────────────────────────────
    def agir(self) -> bool:
        c, cfg = self.cible, self.cfg
        N_OR = cfg["N_ORIGINES"]
        ANNEE0 = cfg["ANNEE_PREMIERE_SURVENANCE"]

        self._log("agir", f"Évaluation n°1 : validation croisée ({cfg['K_PLIS']} plis × "
                          f"{cfg['N_REPETITIONS_CV']} découpages)...")
        self.bt_cv = validation_croisee_ultime(
            self.pool, cfg["K_PLIS"], cfg["GRAINE"], cfg["N_REPETITIONS_CV"], cfg
        )
        self._log("agir", f"   → {self.bt_cv['id'].nunique()} assureurs, {len(self.bt_cv)} paires évaluées.")

        self._log("agir", "Évaluation n°2 : dernière diagonale cachée du triangle cible...")
        X2, y2, J2, A2 = construire_exemples(self.pool, N_OR - 2, cfg)
        self.bt_diag = backtest_derniere_diagonale(c, entrainer(X2, y2, J2, A2, cfg), cfg)

        self._log("agir", "Modèle final : entraînement sur tout le corpus, projection de la cible...")
        X, y, J, A = construire_exemples(self.pool, N_OR - 1, cfg)
        self.modele = entrainer(X, y, J, A, cfg)
        dernier, ultimes = projeter(self.modele, self.modele["mlps"], c["tri"], c["prime"], cfg)
        ibnr_membres = ultimes - dernier
        ibnr_moy = np.maximum(ibnr_membres.mean(axis=0), 0.0)
        cl_res = chain_ladder(c["tri"])
        self._log("agir", f"   → modèle final : {len(y)} exemples, {cfg['N_MODELES']} réseaux.")

        t = pd.DataFrame({
            "annee":         [ANNEE0 + i for i in range(N_OR)],
            "dernier_cumul": dernier,
            "ultime_cl":     cl_res["ultime"].values,
            "ibnr_cl":       cl_res["ibnr"].values,
            "ultime_dl":     dernier + ibnr_moy,
            "ibnr_dl":       ibnr_moy,
            "ibnr_dl_min":   np.maximum(ibnr_membres.min(axis=0), 0.0),
            "ibnr_dl_max":   np.maximum(ibnr_membres.max(axis=0), 0.0),
        })
        t["ecart_pct"] = 100 * (t["ibnr_dl"] / t["ibnr_cl"].replace(0, np.nan) - 1)
        t["ibnr_reel"] = [
            float(c["full"][i, N_OR - 1] - dernier[i]) if c["avec_reel"][i] else np.nan
            for i in range(N_OR)
        ]
        self.tables["projection"] = t
        self.ibnr_dl = float(ibnr_moy.sum())
        totaux = np.maximum(ibnr_membres.sum(axis=1), 0.0)
        self.ibnr_min, self.ibnr_max = float(totaux.min()), float(totaux.max())
        self.ibnr_cl = float(cl_res["ibnr"].sum())
        self.ibnr_reel = (float(t["ibnr_reel"].sum())
                          if c["avec_reel"].all() else None)
        return True

    # ── 3. DÉCIDER ─────────────────────────────────────────────────────────
    def decider(self) -> None:
        s = self.seuils
        res = resume_ultime(self.bt_cv)
        w_cl  = res.loc["Chain-Ladder", "WAPE réserve %"]
        w_dl  = res.loc["Deep Learning (MLP)", "WAPE réserve %"]
        w_rg  = res.loc["Ridge (témoin linéaire)", "WAPE réserve %"]
        self.biais_dl = float(res.loc["Deep Learning (MLP)", "Biais %"])
        self.gain     = float(1 - w_dl / w_cl) if w_cl else 0.0
        self.victoire = taux_victoire(self.bt_cv)
        self._log("decider",
                  f"Évaluation n°1 : WAPE CL {w_cl:.1f} % / Ridge {w_rg:.1f} % / DL {w_dl:.1f} % "
                  f"→ gain DL = {self.gain:+.1%} ; victoire = {self.victoire:.0%} ; biais = {self.biais_dl:+.1f} %")

        if self.gain < s["GAIN_MIN_BACKTEST"]:
            self.statut = "indicatif"
            self.alertes.append(
                f"Le DL ne réduit pas l'erreur d'au moins {s['GAIN_MIN_BACKTEST']:.0%} vs Chain-Ladder : "
                "à utiliser comme contrôle de cohérence, pas comme remplacement."
            )
        if w_dl >= w_rg:
            self.alertes.append("Le MLP ne fait pas mieux que Ridge : la non-linéarité n'apporte rien ici.")
        if abs(self.biais_dl) > 100 * s["BIAIS_ALERTE"]:
            self.alertes.append(
                f"Le DL est biaisé ({self.biais_dl:+.1f} % de l'IBNR réel) : "
                f"{'surestime' if self.biais_dl > 0 else 'sous-estime'} la réserve."
            )
        if len(self.bt_diag):
            rd = resume_diagonale(self.bt_diag)
            self._log("decider",
                      f"Évaluation n°2 (cible, {len(self.bt_diag)} cellules) : "
                      f"MAE CL {rd.loc['Chain-Ladder', 'MAE']:,.0f} / "
                      f"DL {rd.loc['Deep Learning (MLP)', 'MAE']:,.0f} {self.cfg['UNITE']}")

        self.ecart = float(self.ibnr_dl / self.ibnr_cl - 1) if self.ibnr_cl else float("nan")
        if abs(self.ecart) > s["ECART_ALERTE_IBNR"]:
            self.alertes.append(
                f"IBNR DL à {self.ecart:+.1%} de Chain-Ladder (seuil ±{s['ECART_ALERTE_IBNR']:.0%}) : "
                "revue actuarielle recommandée."
            )
        self.dispersion = float((self.ibnr_max - self.ibnr_min) / self.ibnr_dl) if self.ibnr_dl else float("nan")
        if self.dispersion > s["DISPERSION_ALERTE"]:
            self.alertes.append(
                f"Les {self.cfg['N_MODELES']} réseaux divergent "
                f"(fourchette = {self.dispersion:.0%} de la moyenne) : estimation instable."
            )

        # Cohérence avec l'Agent Provisionnement
        self.ibnr_prov = None
        if self.prov:
            cl_prov = self.prov.get("ibnr_chain_ladder_total")
            self.ibnr_prov = self.prov.get("ibnr_retenu_total")
            if cl_prov:
                d_coh = abs(self.ibnr_cl / cl_prov - 1)
                self._log("decider",
                          f"Cohérence : CL de cet agent = {self.ibnr_cl:,.0f} "
                          f"vs Provisionnement = {cl_prov:,.0f} (écart {d_coh:.2%})")
                if d_coh > s["COHERENCE_AGENTS"]:
                    self.alertes.append(
                        f"INCOHÉRENCE : mon Chain-Ladder diffère de l'Agent Provisionnement "
                        f"de {d_coh:.1%} (mêmes données et même unité ?)."
                    )
        else:
            self._log("decider", "Sortie de l'Agent Provisionnement absente : cohérence inter-agents ignorée.")

        for a in self.alertes:
            self._log("decider", "ALERTE : " + a)

    # ── 4. EXPLIQUER ───────────────────────────────────────────────────────
    def expliquer(self) -> dict:
        cfg, u = self.cfg, self.cfg["UNITE"]
        res = resume_ultime(self.bt_cv)
        verdict_txt = {
            "ok": "le DL est plus précis que Chain-Ladder sur l'IBNR réel : estimation alternative crédible",
            "indicatif": "le DL n'est pas nettement plus précis que Chain-Ladder : contrôle de cohérence uniquement",
        }.get(self.statut, self.statut)

        texte = (
            f"Estimation alternative par Deep Learning (ensemble de {cfg['N_MODELES']} MLP) "
            f"pour {self.cible['assureur']} : "
            f"IBNR total = {self.ibnr_dl:,.0f} {u} "
            f"(fourchette {self.ibnr_min:,.0f} à {self.ibnr_max:,.0f}), "
            f"contre {self.ibnr_cl:,.0f} pour Chain-Ladder ({self.ecart:+.1%}). "
            f"Validation croisée sur {self.bt_cv['id'].nunique()} assureurs : "
            f"WAPE CL {res.loc['Chain-Ladder', 'WAPE réserve %']:.1f} % / "
            f"DL {res.loc['Deep Learning (MLP)', 'WAPE réserve %']:.1f} % "
            f"(victoire sur {self.victoire:.0%} des assureurs) ; "
            f"conclusion : {verdict_txt}. Validation actuarielle requise."
        )

        def f(x):
            return None if x is None or (isinstance(x, float) and not np.isfinite(x)) else float(x)

        rd = resume_diagonale(self.bt_diag) if len(self.bt_diag) else None
        proj_cols = ["annee", "dernier_cumul", "ultime_cl", "ibnr_cl", "ultime_dl", "ibnr_dl"]
        decisions = [
            {k: (int(v) if k == "annee" else f(v))
             for k, v in row.items()}
            for row in self.tables["projection"][proj_cols].to_dict("records")
        ]

        self.sortie = {
            "agent":   "deep_learning",
            "statut":  self.statut,
            "unite":   u,
            "cible":   {"assureur": self.cible["assureur"], "grcode": self.cible["id"]},
            "ibnr_dl_total":              f(self.ibnr_dl),
            "ibnr_dl_min":                f(self.ibnr_min),
            "ibnr_dl_max":                f(self.ibnr_max),
            "ibnr_chain_ladder_total":    f(self.ibnr_cl),
            "ecart_vs_chain_ladder_pct":  f(100 * self.ecart),
            "ibnr_provisionnement_retenu": f(self.ibnr_prov),
            "ibnr_reel_observe":          f(self.ibnr_reel),
            "backtest": {
                "assureurs_test":                    int(self.bt_cv["id"].nunique()),
                "wape_reserve_chain_ladder_pct":     f(res.loc["Chain-Ladder", "WAPE réserve %"]),
                "wape_reserve_ridge_pct":            f(res.loc["Ridge (témoin linéaire)", "WAPE réserve %"]),
                "wape_reserve_dl_pct":               f(res.loc["Deep Learning (MLP)", "WAPE réserve %"]),
                "gain_dl_vs_chain_ladder_pct":       f(100 * self.gain),
                "taux_victoire_dl_pct":              f(100 * self.victoire),
                "biais_dl_pct":                      f(self.biais_dl),
                "mae_derniere_diagonale_chain_ladder": f(rd.loc["Chain-Ladder", "MAE"]) if rd is not None else None,
                "mae_derniere_diagonale_dl":           f(rd.loc["Deep Learning (MLP)", "MAE"]) if rd is not None else None,
            },
            "decisions": decisions,
            "alertes":   self.alertes,
            "journal":   self.journal,
            "explication": texte,
        }
        return self.sortie

    def executer(self) -> dict:
        """Chaîne complète observer → agir → décider → expliquer."""
        if self.observer():
            self.agir()
            self.decider()
            return self.expliquer()
        return {
            "agent": "deep_learning",
            "statut": self.statut,
            "alertes": self.alertes,
            "journal": self.journal,
        }
