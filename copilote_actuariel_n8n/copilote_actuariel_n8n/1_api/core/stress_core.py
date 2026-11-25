# AUTO-GÉNÉRÉ depuis Agent6_Scenarios_Stress-chat.ipynb (build_modules.py) - ne pas éditer à la main
import matplotlib
matplotlib.use('Agg')
# !pip -q install transformers sentencepiece

import os, re, json, glob, math, warnings
from dataclasses import dataclass, asdict
from typing import Optional, List, Dict, Any

import numpy as np
import pandas as pd
import matplotlib
import matplotlib.pyplot as plt

warnings.filterwarnings("ignore")
pd.options.display.float_format = "{:,.1f}".format

# Couleurs sobres et lisibles (daltonisme-friendly) : bleu = base, orange = stress, gris = neutre
C_BASE, C_STRESS, C_NEUTRAL, C_GOOD, C_BAD = "#2F6DB5", "#E07B00", "#8A8F98", "#2A9D6F", "#C8372D"
plt.rcParams.update({
    "figure.dpi": 110, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.alpha": 0.25, "axes.titleweight": "bold", "font.size": 10,
})

CONFIG = {
    # --- Données ---
    "GRCODE": 353,                    # assureur (groupe) choisi dans le fichier CAS. 353 = Celina Mut Grp
    "TRIANGLE_COL": "CumPaidLoss",    # triangle principal : "CumPaidLoss" (payé) ou "IncurredLosses" (survenu)
    "UNITE": "milliers USD",          # unité du fichier CAS (Schedule P, en milliers de dollars)
    # --- Hypothèses économiques (hypothèses de travail) ---
    "INFLATION_BASE": 0.03,           # inflation sinistres « implicite » dans l'historique (3 %)
    "BASE_RATE": 0.03,                # courbe des taux plate de base (3 %) pour actualiser et valoriser
    "ASSET_COVER": 1.20,              # actifs obligataires = 120 % du Best Estimate de base (hypothèse)
    # Échelle d'obligations : (nom, poids dans le portefeuille, coupon annuel, maturité en années)
    "BOND_LADDER": [
        ("Oblig. 1 an", 0.10, 0.020, 1),
        ("Oblig. 3 ans", 0.25, 0.025, 3),
        ("Oblig. 5 ans", 0.30, 0.030, 5),
        ("Oblig. 7 ans", 0.20, 0.035, 7),
        ("Oblig. 10 ans", 0.15, 0.040, 10),
    ],
    # --- Garde-fous : chocs hors de ces bornes = demande refusée/à clarifier ---
    "LIMITS": {"dev_shock": (-0.50, 1.00), "inflation": (-0.05, 0.30), "rate_bps": (-500, 1000)},
    # --- LLM (cours Lab 7.1) ---
    "USE_LLM": False,                  # False = routage 100 % règles (plus rapide, sans GPU)
    "LLM_MODEL": "google/flan-t5-base",
    "OUT_DIR": "outputs_agent6",
}


def find_csv() -> str:
    """Cherche le CSV ; sur Colab, propose l'upload s'il n'est pas trouvé."""
    candidates = glob.glob("ppauto*.csv") + glob.glob("/content/ppauto*.csv") + glob.glob("/content/*.csv")
    if candidates:
        return candidates[0]
    try:
        from google.colab import files          # disponible uniquement dans Colab
        print("Sélectionnez le fichier ppauto_pos98-07.csv ...")
        up = files.upload()
        return list(up.keys())[0]
    except ImportError:
        raise FileNotFoundError("Placez ppauto_pos98-07.csv dans le dossier courant.")


@dataclass
class Portfolio:
    """Portefeuille prêt pour l'agent : c'est l'interface avec l'Agent Provisionnement / Qualité des données."""
    name: str
    ay: np.ndarray                     # années de survenance (ex. 1998..2007)
    tri_main: np.ndarray               # triangle cumulé principal (NaN en dessous de la diagonale)
    tri_paid: np.ndarray               # triangle cumulé des PAIEMENTS (sert aux flux de trésorerie)
    main_col: str                      # nom de la colonne du triangle principal
    unit: str
    actual_main: Optional[np.ndarray] = None   # valeurs réelles lag max (pour le backtest), si connues
    posted_reserve: Optional[float] = None     # provision comptabilisée 2007 (info CAS), si connue


def build_triangle(df: pd.DataFrame, grcode: int, col: str, last_cal_year: Optional[int] = None):
    """Construit (triangle supérieur, valeurs complètes) pour UN assureur et UNE colonne."""
    s = df[df["GRCODE"] == grcode]
    full = s.pivot(index="AccidentYear", columns="DevelopmentLag", values=col).sort_index()
    # année calendaire = AccidentYear + lag - 1 ; on garde ce qui est connu à la date d'arrêt
    last_cal_year = last_cal_year or int(s["AccidentYear"].max())
    cal = np.add.outer(full.index.values, full.columns.values - 1)
    upper = full.where(cal <= last_cal_year)
    return upper, full


def load_portfolio(csv_path: str, cfg: dict) -> Portfolio:
    df = pd.read_csv(csv_path)
    g = cfg["GRCODE"]
    if g not in df["GRCODE"].unique():
        raise ValueError(f"GRCODE {g} absent du fichier.")
    name = df.loc[df["GRCODE"] == g, "GRNAME"].iloc[0]
    up_main, full_main = build_triangle(df, g, cfg["TRIANGLE_COL"])
    up_paid, _ = build_triangle(df, g, "CumPaidLoss")
    posted = float(df.loc[df["GRCODE"] == g, "PostedReserves2007"].iloc[0])
    return Portfolio(
        name=f"{name} (GRCODE {g})", ay=up_main.index.values.astype(int),
        tri_main=up_main.values.astype(float), tri_paid=up_paid.values.astype(float),
        main_col=cfg["TRIANGLE_COL"], unit=cfg["UNITE"],
        actual_main=full_main.values[:, -1].astype(float), posted_reserve=posted,
    )




@dataclass
class Scenario:
    """Un scénario = un jeu d'hypothèses explicites (c'est ce que l'agent déduit de la phrase en langage naturel)."""
    name: str = "Base"
    dev_shock: float = 0.0                   # +0.10 = +10 % sur les facteurs de développement
    dev_mode: str = "development"            # "development" (défaut, f' = 1+(f-1)(1+s)) ou "multiplicative" (f' = f(1+s))
    dev_lags: Optional[List[int]] = None     # facteurs touchés (j = passage du lag j au lag j+1) ; None = tous
    infl_base: float = 0.03                  # inflation « de base » (déjà dans l'historique)
    infl_stress: Optional[float] = None      # inflation stressée ; None = pas de choc d'inflation
    rate_shock_bps: float = 0.0              # choc parallèle de la courbe des taux (points de base)


def cl_factors(tri: np.ndarray) -> np.ndarray:
    """Facteurs Chain-Ladder pondérés par le volume (moyenne de toutes les années disponibles)."""
    n, m = tri.shape
    f = np.ones(m - 1)
    for j in range(m - 1):
        ok = ~np.isnan(tri[:, j + 1])                   # lignes où les âges j et j+1 sont observés
        f[j] = tri[ok, j + 1].sum() / tri[ok, j].sum()
    return f


def apply_dev_shock(f: np.ndarray, scen: Scenario) -> np.ndarray:
    """Applique le choc aux facteurs sélectionnés."""
    f2 = f.copy()
    idx = range(len(f)) if scen.dev_lags is None else [j - 1 for j in scen.dev_lags if 1 <= j <= len(f)]
    for j in idx:
        if scen.dev_mode == "development":
            f2[j] = 1.0 + (f[j] - 1.0) * (1.0 + scen.dev_shock)
        else:
            f2[j] = f[j] * (1.0 + scen.dev_shock)
    return f2


def develop(tri: np.ndarray, ay: np.ndarray, scen: Scenario) -> Dict[str, Any]:
    """Projette le triangle sous un scénario. Retourne ultimates, provisions et flux futurs."""
    n, m = tri.shape
    f_base = cl_factors(tri)
    f_str = apply_dev_shock(f_base, scen)

    last = np.array([np.max(np.where(~np.isnan(tri[i]))[0]) for i in range(n)])   # dernier âge observé par ligne
    latest = np.array([tri[i, last[i]] for i in range(n)])                         # dernière diagonale
    last_cal = int(max(ay[i] + last[i] for i in range(n)))                         # dernière année calendaire connue

    # facteur d'inflation différentiel (stress / base) par année calendaire future
    ratio = 1.0 if scen.infl_stress is None else (1 + scen.infl_stress) / (1 + scen.infl_base)

    inc = np.zeros((n, m))                       # paiements futurs incrémentaux (après stress)
    cum = tri.copy()
    cf_by_k = np.zeros(m)                        # flux agrégé par année calendaire future k = 1..m-1
    for i in range(n):
        for j in range(last[i] + 1, m):
            cum_prev = cum[i, j - 1]
            raw_inc = cum_prev * f_str[j - 1] - cum_prev          # incrément projeté par Chain-Ladder
            k = int(ay[i] + j - last_cal)                          # années calendaires après la date d'arrêt (≥ 1)
            inc[i, j] = raw_inc * ratio ** k                       # on gonfle le paiement futur par l'inflation relative
            cum[i, j] = cum_prev + inc[i, j]
            cf_by_k[k] += inc[i, j]

    ultimate = np.array([cum[i, -1] for i in range(n)])
    return {"f_base": f_base, "f_stress": f_str, "latest": latest, "ultimate": ultimate,
            "reserve": ultimate - latest, "cf": cf_by_k[1:], "last_cal": last_cal}




def bond_price(coupon: float, maturity: int, y: float, face: float = 100.0) -> float:
    """Prix d'une obligation à coupon annuel, rendement y."""
    t = np.arange(1, maturity + 1)
    return float(np.sum(coupon * face / (1 + y) ** t) + face / (1 + y) ** maturity)


def pv_cashflows(cf: np.ndarray, r: float) -> float:
    """Valeur actuelle de flux annuels k=1,2,... payés en milieu d'année (exposant k − 0,5)."""
    k = np.arange(1, len(cf) + 1)
    return float(np.sum(cf / (1 + r) ** (k - 0.5)))


class StressEngine:
    """Moteur de calcul : évalue un scénario (provisions + BE + actifs + fonds propres)."""

    def __init__(self, pf: Portfolio, cfg: dict):
        self.pf, self.cfg = pf, cfg
        self.r0 = cfg["BASE_RATE"]
        base = self.evaluate(Scenario(infl_base=cfg["INFLATION_BASE"]), _calibrating=True)
        # Calibrage des nominaux : valeur de marché totale des actifs = ASSET_COVER × BE de base
        self.mv_target = cfg["ASSET_COVER"] * base["BE"]
        self.faces = []
        for _, w, c, T in cfg["BOND_LADDER"]:
            p = bond_price(c, T, self.r0)
            self.faces.append(w * self.mv_target / p * 100.0)    # nominal tel que MV_b = w × MV_total
        self.base = self.evaluate(Scenario(infl_base=cfg["INFLATION_BASE"]))

    def asset_value(self, r: float) -> float:
        return float(sum(F * bond_price(c, T, r) / 100.0 for F, (_, _, c, T) in zip(self.faces, self.cfg["BOND_LADDER"])))

    def evaluate(self, scen: Scenario, _calibrating: bool = False) -> Dict[str, Any]:
        pf = self.pf
        main = develop(pf.tri_main, pf.ay, scen)
        paid = main if pf.main_col == "CumPaidLoss" else develop(pf.tri_paid, pf.ay, scen)
        r = self.r0 + scen.rate_shock_bps / 1e4
        be = pv_cashflows(paid["cf"], r)
        out = {"main": main, "paid": paid, "r": r, "BE": be,
               "reserve_total": float(main["reserve"].sum()), "ultimate_total": float(main["ultimate"].sum()),
               "cf_undiscounted": float(paid["cf"].sum())}
        if not _calibrating:
            out["assets"] = self.asset_value(r)
            out["own_funds"] = out["assets"] - be
        return out

    def durations(self) -> Dict[str, float]:
        """Duration modifiée et convexité numériques (différences finies) des actifs et des passifs."""
        h = 1e-4
        A0, Ap, Am = self.asset_value(self.r0), self.asset_value(self.r0 + h), self.asset_value(self.r0 - h)
        cf = self.base["paid"]["cf"]
        L0, Lp, Lm = pv_cashflows(cf, self.r0), pv_cashflows(cf, self.r0 + h), pv_cashflows(cf, self.r0 - h)
        return {"D_actifs": -(Ap - Am) / (2 * h * A0), "C_actifs": (Ap + Am - 2 * A0) / (h ** 2 * A0),
                "D_passifs": -(Lp - Lm) / (2 * h * L0), "C_passifs": (Lp + Lm - 2 * L0) / (h ** 2 * L0)}

NUM = r"(\d+(?:[.,]\d+)?)"
NEG_WORDS = ("baiss", "diminu", "chute", "recul", "décroi", "decroi", "réduc", "reduc", "descend", "moins", "détérior")


def _f(x: str) -> float:
    return float(x.replace(",", "."))


def _sign(clause: str, num_match_start: int) -> int:
    """Signe du choc : signe explicite (+/−) devant le nombre, sinon mots de direction (baisse...), sinon positif."""
    before = clause[max(0, num_match_start - 3):num_match_start]
    if "-" in before:
        return -1
    if "+" in before:
        return +1
    return -1 if any(w in clause for w in NEG_WORDS) else +1


def parse_scenario_rules(question: str, cfg: dict = CONFIG) -> Dict[str, Any]:
    """Transforme une question en Scenario par règles. Retourne aussi ce qui est reconnu / manquant."""
    q = question.lower().replace("−", "-").replace("–", "-").replace("’", "'")
    scen = Scenario(infl_base=cfg["INFLATION_BASE"])
    found, missing, names = [], [], []

    # facteurs sélectionnés (« lags 1 à 3 », « âge 2 »)
    m = re.search(r"(?:lags?|âges?|ages?|périodes?)\s*(\d+)\s*(?:à|a|-)\s*(\d+)", q)
    if m:
        scen.dev_lags = list(range(int(m.group(1)), int(m.group(2)) + 1))
    else:
        m = re.search(r"(?:lag|âge|age|période)\s*(\d+)", q)
        if m:
            scen.dev_lags = [int(m.group(1))]
    if re.search(r"multiplicatif|littéral|litteral", q):
        scen.dev_mode = "multiplicative"

    # une « clause » par choc : on coupe sur « et », « puis », « ; »
    for clause in re.split(r"\bet\b|\bpuis\b|;|\bainsi que\b", q):
        clause = clause.strip()
        if not clause:
            continue
        # --- 1) inflation (testée avant « taux » à cause de « taux d'inflation ») ---
        if "inflation" in clause:
            pts = re.search(r"([+-]?\s*)" + NUM + r"\s*(?:points?|pts?)\b(?!\s*de base)", clause)
            ft = re.search(r"de\s*" + NUM + r"\s*%?\s*(?:à|a|vers|->|→)\s*" + NUM + r"\s*%", clause)
            to = re.search(r"(?:à|a|vers|->|→)\s*" + NUM + r"\s*%", clause)
            pct = re.search(NUM + r"\s*%", clause)
            if ft:
                scen.infl_base, scen.infl_stress = _f(ft.group(1)) / 100, _f(ft.group(2)) / 100
            elif pts:
                s = _sign(clause, pts.start(2))
                scen.infl_stress = scen.infl_base + s * _f(pts.group(2)) / 100
            elif to:
                scen.infl_stress = _f(to.group(1)) / 100
            elif pct:
                scen.infl_stress = _f(pct.group(1)) / 100
            else:
                missing.append("amplitude du choc d'inflation")
                continue
            found.append("inflation"); names.append(f"Inflation {scen.infl_base:.1%}→{scen.infl_stress:.1%}")
        # --- 2) facteurs de développement ---
        elif re.search(r"facteur|développement|developpement|chain|cadence", clause):
            pct = re.search(NUM + r"\s*%", clause)
            if pct:
                scen.dev_shock = _sign(clause, pct.start(1)) * _f(pct.group(1)) / 100
                found.append("dev"); names.append(f"Facteurs {scen.dev_shock:+.0%}")
            else:
                missing.append("amplitude du choc sur les facteurs (en %)")
        # --- 3) taux d'intérêt ---
        elif re.search(r"\btaux\b|rendement|courbe|\bpb\b|bps|points? de base", clause):
            bps = re.search(NUM + r"\s*(?:pbs?|bps?|points? de base|basis points?)", clause)
            pc = re.search(NUM + r"\s*(?:%|points?)", clause)
            if bps:
                scen.rate_shock_bps = _sign(clause, bps.start(1)) * _f(bps.group(1))
            elif pc:
                scen.rate_shock_bps = _sign(clause, pc.start(1)) * _f(pc.group(1)) * 100
            else:
                missing.append("amplitude du choc de taux (en points de base)")
                continue
            found.append("taux"); names.append(f"Taux {scen.rate_shock_bps:+.0f} pb")

    scen.name = " + ".join(names) if names else "Aucun choc reconnu"
    return {"scenario": scen, "types": found, "missing": missing}

LABEL_TO_TYPE = {"development": "dev", "inflation": "inflation", "interest": "taux", "other": "autre"}

PROMPTS = {
    "V1": "Question: {q}\nWhat kind of insurance stress scenario is this?",
    "V2": (
        "Classify the question as: development, inflation, interest or other.\n\n"
        "Question: Que devient l'IBNR si les facteurs de développement augmentent de 10 % ?\nType: development\n\n"
        "Question: Que se passe-t-il si l'inflation des sinistres passe de 3 % à 5 % ?\nType: inflation\n\n"
        "Question: Et si les taux d'intérêt baissent de 100 points de base ?\nType: interest\n\n"
        "Question: {q}\nType:"
    ),
    "V3": (
        "You are an actuarial assistant that ROUTES stress-test questions. "
        "Answer with exactly ONE word among: development, inflation, interest, other.\n"
        "- development = change of the claims development (age-to-age) factors\n"
        "- inflation = change of claims inflation\n"
        "- interest = change of interest rates / yield curve / bond portfolio\n"
        "- other = anything else (regulation, comparison of methods, general question). Never guess.\n\n"
        "Question: Que devient l'IBNR si les facteurs de développement augmentent de 10 % ?\nType: development\n"
        "Question: Que se passe-t-il si l'inflation des sinistres passe de 3 % à 5 % ?\nType: inflation\n"
        "Question: Et si les taux d'intérêt baissent de 100 points de base ?\nType: interest\n"
        "Question: Quelle est l'importance du Best Estimate dans Solvabilité II ?\nType: other\n"
        "Question: {q}\nType:"
    ),
}

# Jeu de test étiqueté à la main pour comparer V1/V2/V3 (précision de routage)
EVAL_QUESTIONS = [
    ("Que devient l'IBNR si les facteurs de développement augmentent de 10 % ?", "dev"),
    ("Et si les facteurs de développement baissent de 5 % ?", "dev"),
    ("Chain-Ladder avec des facteurs 15 % plus élevés ?", "dev"),
    ("Que se passe-t-il si l'inflation des sinistres passe de 3 % à 5 % ?", "inflation"),
    ("Les sinistres coûtent 2 points de plus par an, quel impact sur la provision ?", "inflation"),
    ("Et si l'inflation passait à 8 % ?", "inflation"),
    ("Que devient le portefeuille si les taux d'intérêt baissent de 100 points de base ?", "taux"),
    ("Que se passe-t-il si les taux augmentent de 200 points de base ?", "taux"),
    ("Impact d'une remontée de la courbe des taux de 1 % sur les obligations ?", "taux"),
    ("Quelle est l'importance du Best Estimate dans Solvabilité II ?", "autre"),
    ("Compare Chain-Ladder et Bornhuetter-Ferguson.", "autre"),
    ("Quelles exigences réglementaires pour les provisions techniques ?", "autre"),
]

_LLM = {"tok": None, "model": None, "ok": None}


def load_llm() -> bool:
    """Charge FLAN-T5 une seule fois (comme au Lab 7.1). Retourne False si indisponible (pas de réseau, etc.)."""
    if _LLM["ok"] is not None:
        return _LLM["ok"]
    try:
        from transformers import AutoTokenizer, AutoModelForSeq2SeqLM
        _LLM["tok"] = AutoTokenizer.from_pretrained(CONFIG["LLM_MODEL"])
        _LLM["model"] = AutoModelForSeq2SeqLM.from_pretrained(CONFIG["LLM_MODEL"])
        _LLM["ok"] = True
    except Exception as e:                                   # pas de réseau / pas de transformers
        print("LLM indisponible -> routage par règles uniquement :", type(e).__name__)
        _LLM["ok"] = False
    return _LLM["ok"]


def llm_generate(prompt: str) -> str:
    """Génération déterministe (pas d'échantillonnage) pour des résultats reproductibles."""
    tok, model = _LLM["tok"], _LLM["model"]
    inputs = tok(prompt, return_tensors="pt", truncation=True, max_length=512)
    out = model.generate(**inputs, max_new_tokens=8, do_sample=False)
    return tok.decode(out[0], skip_special_tokens=True)


def normalize_label(text: str) -> str:
    """Garde-fou de format : on accepte seulement un des 4 labels ; sinon « invalide »."""
    t = text.lower()
    for key, typ in LABEL_TO_TYPE.items():
        if key in t:
            return typ
    return "invalide"


def llm_route(question: str, version: str = "V3") -> str:
    return normalize_label(llm_generate(PROMPTS[version].format(q=question)))


def evaluate_prompts(versions=("V1", "V2", "V3")) -> pd.DataFrame:
    """Compare les versions de prompt sur le jeu étiqueté (précision + exemples d'erreurs)."""
    if not load_llm():
        print("Évaluation des prompts ignorée (LLM indisponible).")
        return pd.DataFrame()
    rows = []
    for v in versions:
        preds = [llm_route(q, v) for q, _ in EVAL_QUESTIONS]
        gold = [g for _, g in EVAL_QUESTIONS]
        acc = float(np.mean([p == g for p, g in zip(preds, gold)]))
        bad = [(q[:40], p) for (q, g), p in zip(EVAL_QUESTIONS, preds) if p != g][:3]
        rows.append({"version": v, "précision": acc, "invalides": preds.count("invalide"), "exemples d'erreurs": bad})
    return pd.DataFrame(rows)




def fmt(x: float, nd: int = 0) -> str:
    """Format lisible : 1 234 567."""
    return f"{x:,.{nd}f}".replace(",", " ")


def pct(a: float, b: float) -> Optional[float]:
    return None if b == 0 else (a - b) / abs(b) * 100.0


def validate_limits(scen: Scenario, cfg: dict) -> List[str]:
    """Refuse les chocs aberrants plutôt que de calculer n'importe quoi."""
    L, errs = cfg["LIMITS"], []
    if not L["dev_shock"][0] <= scen.dev_shock <= L["dev_shock"][1]:
        errs.append(f"Choc sur facteurs {scen.dev_shock:+.0%} hors bornes {L['dev_shock']}")
    if scen.infl_stress is not None and not L["inflation"][0] <= scen.infl_stress <= L["inflation"][1]:
        errs.append(f"Inflation {scen.infl_stress:.1%} hors bornes {L['inflation']}")
    if not L["rate_bps"][0] <= scen.rate_shock_bps <= L["rate_bps"][1]:
        errs.append(f"Choc de taux {scen.rate_shock_bps:+.0f} pb hors bornes {L['rate_bps']}")
    return errs


def build_report(engine: StressEngine, scen: Scenario, question: str = "") -> Dict[str, Any]:
    pf, base, st = engine.pf, engine.base, engine.evaluate(scen)
    is_paid = pf.main_col == "CumPaidLoss"
    label = "Provision totale (Ultimate − payé)" if is_paid else "IBNR (Ultimate − survenu)"
    warnings_ = []

    # --- tableau par année de survenance ---
    rows = []
    for i, a in enumerate(pf.ay):
        b_r, s_r = base["main"]["reserve"][i], st["main"]["reserve"][i]
        rows.append({"annee_survenance": int(a), "ultimate_base": float(base["main"]["ultimate"][i]),
                     "ultimate_stress": float(st["main"]["ultimate"][i]),
                     "provision_base": float(b_r), "provision_stress": float(s_r),
                     "delta": float(s_r - b_r), "delta_pct": pct(s_r, b_r)})
    sens = sorted([r for r in rows if r["delta"] > 0], key=lambda r: -r["delta"])[:3]

    # --- alertes de modélisation (garde-fous du rapport §6.3 et §7.5) ---
    n_hit = len(range(len(base["main"]["f_base"]))) if scen.dev_lags is None else len(scen.dev_lags)
    if scen.dev_shock > 0 and scen.dev_mode == "multiplicative" and n_hit > 3:
        warnings_.append(f"Choc multiplicatif composé sur {n_hit} facteurs : l'Ultimate des années récentes augmente "
                         f"d'environ (1+s)^{n_hit} — résultat volontairement sévère. "
                         "Comparer avec dev_mode='development' (choc sur la part restant à développer).")
    if np.any((st["main"]["f_stress"] < 1.0) & (st["main"]["f_base"] >= 1.0)):
        warnings_.append("Certains facteurs stressés sont < 1 (développement négatif) : vérifier la plausibilité.")
    if pf.main_col == "IncurredLosses":
        warnings_.append("Triangle survenu : les flux de trésorerie (taux) sont tirés du triangle des paiements.")
    if abs(scen.rate_shock_bps) > 0:
        warnings_.append("Choc de taux parallèle sur une courbe plate ; actifs = échelle d'obligations hypothétique, "
                         "à remplacer par le vrai portefeuille de l'assureur si disponible.")
    missing_data = ["SCR / marge de risque (non calculables : données de capital absentes)",
                    "Portefeuille obligataire réel (valeur de marché, coupon, maturité) : échelle hypothétique utilisée"]

    # --- backtest hors échantillon : le Chain-Ladder de base prédit-il la réalité 2008-2016 ? ---
    backtest = None
    if pf.actual_main is not None and not np.isnan(pf.actual_main).any():
        real_res = float(np.sum(pf.actual_main - base["main"]["latest"]))
        backtest = {"provision_chain_ladder": base["reserve_total"], "provision_reelle_observee": real_res,
                    "ecart_pct": pct(base["reserve_total"], real_res)}

    report = {
        "agent": "Scénarios & Stress", "question": question, "portefeuille": pf.name, "unite": pf.unit,
        "statut": "ok", "type_provision": label,
        "hypotheses": {**asdict(scen), "taux_base": engine.r0, "couverture_actifs": CONFIG["ASSET_COVER"],
                       "triangle": pf.main_col, "tail_factor": 1.0},
        "provision": {"base": base["reserve_total"], "stress": st["reserve_total"],
                      "delta": st["reserve_total"] - base["reserve_total"],
                      "delta_pct": pct(st["reserve_total"], base["reserve_total"])},
        "ultimate": {"base": base["ultimate_total"], "stress": st["ultimate_total"],
                     "delta": st["ultimate_total"] - base["ultimate_total"],
                     "delta_pct": pct(st["ultimate_total"], base["ultimate_total"])},
        "best_estimate": {"base": base["BE"], "stress": st["BE"], "delta": st["BE"] - base["BE"],
                          "delta_pct": pct(st["BE"], base["BE"])},
        "actifs": {"base": base["assets"], "stress": st["assets"], "delta": st["assets"] - base["assets"],
                   "delta_pct": pct(st["assets"], base["assets"])},
        "fonds_propres_simplifies": {"base": base["own_funds"], "stress": st["own_funds"],
                                     "delta": st["own_funds"] - base["own_funds"],
                                     "delta_pct": pct(st["own_funds"], base["own_funds"])},
        "facteurs": {"base": base["main"]["f_base"].tolist(), "stress": st["main"]["f_stress"].tolist()},
        "par_annee": rows, "annees_les_plus_sensibles": [r["annee_survenance"] for r in sens],
        "backtest_hors_echantillon": backtest,
        "provision_comptabilisee_2007_info": pf.posted_reserve,
        "alertes": warnings_, "donnees_manquantes": missing_data,
    }
    report["resume_texte"] = explain(report)
    return report


def explain(r: Dict[str, Any]) -> str:
    """Explication par GABARIT : chaque chiffre vient du moteur (aucune valeur inventée par un LLM)."""
    u, h = r["unite"], r["hypotheses"]
    def line(lbl, d):
        return f"- {lbl} : {fmt(d['base'])} → {fmt(d['stress'])} {u} (Δ = {d['delta']:+,.0f}".replace(",", " ") + \
               (f", {d['delta_pct']:+.1f} %)" if d["delta_pct"] is not None else ")")
    parts = [f"Scénario : {h['name']} — portefeuille {r['portefeuille']}.",
             line(r["type_provision"], r["provision"]), line("Ultimate total", r["ultimate"]),
             line("Best Estimate actualisé", r["best_estimate"]), line("Actifs obligataires", r["actifs"]),
             line("Fonds propres simplifiés (Actifs − BE)", r["fonds_propres_simplifies"])]
    if r["annees_les_plus_sensibles"]:
        parts.append("Années de survenance les plus touchées : " + ", ".join(map(str, r["annees_les_plus_sensibles"])) + ".")
    parts += ["Alerte : " + a for a in r["alertes"]]
    parts.append("Aide à la décision : résultat soumis à validation actuarielle.")
    return "\n".join(parts)


ENGINE = None   # construit à la volée à partir du triangle nettoyé


def agent_scenarios_stress(question: str, engine: StressEngine = None, scenario: Scenario = None,
                           use_llm: bool = None) -> Dict[str, Any]:
    """POINT D'ENTRÉE de l'agent. Soit une question en français, soit un Scenario déjà structuré (venant de l'Orchestrateur)."""
    engine = engine or ENGINE
    use_llm = CONFIG["USE_LLM"] if use_llm is None else use_llm
    trace = []

    # 1) extraction des chocs (règles déterministes)
    if scenario is None:
        parsed = parse_scenario_rules(question)
        scenario, types, missing = parsed["scenario"], parsed["types"], parsed["missing"]
        trace.append(f"règles : types={types}, manquants={missing}")
    else:
        types, missing = ["structuré"], []

    # 2) routage LLM (optionnel) + recoupement avec les règles
    if use_llm and question and load_llm():
        label = llm_route(question, "V3")
        trace.append(f"LLM V3 -> {label}")
        if types and label not in types and label != "invalide":
            trace.append("désaccord LLM/règles : les règles (déterministes) priment")
        if not types and label in ("dev", "inflation", "taux"):
            missing = missing or [f"chiffre du choc de type « {label} »"]

    # 3) clarification si rien d'exploitable (règle anti-hallucination : on ne devine pas)
    if not types:
        return {"agent": "Scénarios & Stress", "statut": "clarification_requise", "question": question,
                "message": "Aucun choc quantifié détecté. Précisez par ex. : « facteurs de développement +10 % », "
                           "« inflation de 3 % à 5 % » ou « taux −100 pb ».", "manquant": missing, "trace": trace}
    if missing:
        trace.append("éléments manquants : " + "; ".join(missing))

    # 4) garde-fous sur l'amplitude
    errs = validate_limits(scenario, CONFIG)
    if errs:
        return {"agent": "Scénarios & Stress", "statut": "refuse", "question": question, "erreurs": errs, "trace": trace}

    # 5) calcul + rapport
    report = build_report(engine, scenario, question)
    report["trace"] = trace
    if missing:
        report["alertes"].append("Choc partiellement reconnu, manquant : " + "; ".join(missing))
    return report
