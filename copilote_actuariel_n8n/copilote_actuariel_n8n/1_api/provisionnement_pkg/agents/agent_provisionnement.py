"""Agent : observe -> décide -> agit -> explique. Les règles sont dans regles.py."""
import numpy as np
import pandas as pd
from .provisionnement import MoteurProvisionnement
from .regles import SEUILS


class AgentProvisionnement:
    def __init__(self, donnees: pd.DataFrame, primes: pd.Series = None):
        self.donnees = donnees
        self.primes = primes
        self.journal = []
        self.reserve = None

    def _log(self, etape, message):
        self.journal.append({"etape": etape, "message": message})

    def executer(self) -> dict:
        self.journal = []
        alertes, decisions = [], []
        n_ann = self.donnees["annee_survenance"].nunique()
        base = {"agent": "Provisionnement"}
        # ---- OBSERVER
        self._log("observer", f"{n_ann} années de survenance, primes {'disponibles' if self.primes is not None else 'absentes'}.")
        if n_ann < SEUILS["min_annees_historique"]:
            msg = (f"Historique insuffisant : {n_ann} années < minimum {SEUILS['min_annees_historique']}. "
                   "Les facteurs de développement ne seraient pas fiables : calcul refusé.")
            self._log("decider", msg)
            return {**base, "statut": "refus", "ibnr_retenu_total": None, "ibnr_chain_ladder_total": None,
                    "sp_attendu_bf": None, "alertes": [msg], "decisions": [], "journal": self.journal}
        mot = MoteurProvisionnement(self.donnees)
        cl = mot.chain_ladder()
        tab_mack, err_tot = mot.mack()
        ibnr_cl = float(cl["ibnr"].sum())
        cv = err_tot / ibnr_cl if ibnr_cl > 0 else float("nan")
        self._log("observer", f"Chain-Ladder : IBNR {ibnr_cl:,.0f} ; Mack : erreur standard {err_tot:,.0f} (CV {cv:.1%}).")
        if cv > SEUILS["cv_mack_alerte"]:
            alertes.append(f"Incertitude élevée : CV de Mack {cv:.1%} > {SEUILS['cv_mack_alerte']:.0%}.")
        bt, mae = mot.backtest_derniere_diagonale()
        err_rel = float(bt["erreur_pct"].abs().mean()) if len(bt) else 0.0
        self._log("observer", f"Backtest dernière diagonale : erreur absolue moyenne {mae:,.0f} ({err_rel:.1%}).")
        if err_rel > SEUILS["erreur_backtest_alerte"]:
            alertes.append(f"Backtest : Chain-Ladder se trompe de {err_rel:.1%} en moyenne sur la dernière diagonale.")
        # changement de cadence (dernière diagonale vs historique)
        C = mot.triangle.values.astype(float)
        f = mot._facteurs_de(C)
        L = mot._dernier_idx(C)
        ecarts = [((C[i, L[i]] / C[i, L[i] - 1] - 1) / (f[L[i] - 1] - 1) - 1)
                  for i in range(len(C)) if L[i] >= 1 and f[L[i] - 1] - 1 > 0.01]
        if ecarts and abs(np.mean(ecarts)) > SEUILS["changement_cadence_alerte"]:
            sens = "plus rapide" if np.mean(ecarts) > 0 else "plus lente"
            alertes.append(f"Changement de cadence : la dernière diagonale se développe {sens} que l'historique ({np.mean(ecarts):+.0%}).")
            self._log("observer", alertes[-1])
        # ---- DÉCIDER
        pct = 1 / cl["cdf"]
        mature = pct >= SEUILS["seuil_paye_chain_ladder"]
        a_primes = self.primes is not None and len(self.primes) > 0
        sp = None
        if a_primes:
            p = self.primes.reindex(cl.index)
            ratios = (cl["ultimate"] / p).replace([np.inf, -np.inf], np.nan)
            sp_src = ratios[mature & p.notna()].dropna()
            if len(sp_src):
                sp = float(sp_src.median())
                self._log("decider", f"S/P attendu BF = {sp:.1%} (médiane des années matures).")
            else:
                sp = SEUILS["sp_attendu_defaut"]
                alertes.append(f"Aucune année mature pour estimer le S/P attendu : valeur par défaut {sp:.0%} utilisée.")
        bf = mot.bornhuetter_ferguson(self.primes, sp) if a_primes else None
        # ---- AGIR
        retenu = {}
        fragile = False
        for an in cl.index:
            if mature[an]:
                meth, ib, raison = "chain_ladder", cl.loc[an, "ibnr"], f"{pct[an]:.0%} déjà payé (≥ {SEUILS['seuil_paye_chain_ladder']:.0%}) : développement observé fiable."
            elif a_primes and pd.notna(bf.loc[an, "ibnr_bf"]):
                meth, ib = "bornhuetter_ferguson", bf.loc[an, "ibnr_bf"]
                raison = f"{pct[an]:.0%} payé seulement : Chain-Ladder instable, BF ancre sur prime × S/P ({sp:.0%})."
                ecart = (ib - cl.loc[an, "ibnr"]) / cl.loc[an, "ibnr"] if cl.loc[an, "ibnr"] else 0
                if abs(ecart) > SEUILS["ecart_bf_cl_alerte"]:
                    alertes.append(f"Survenance {an} : BF diffère de Chain-Ladder de {ecart:+.0%}.")
            else:
                meth, ib = "chain_ladder", cl.loc[an, "ibnr"]
                raison = f"{pct[an]:.0%} payé, mais pas de prime : BF impossible, Chain-Ladder faute de mieux."
                fragile = True
            retenu[an] = float(ib)
            decisions.append({"annee_survenance": int(an), "methode": meth, "pct_paye": float(pct[an]),
                              "ibnr": float(ib), "ibnr_chain_ladder": float(cl.loc[an, "ibnr"]), "raison": raison})
            self._log("decider", f"{an} : {meth} — {raison}")
        if fragile:
            alertes.append("Primes absentes pour des années peu développées : Chain-Ladder seul, estimation fragile.")
        self.reserve = pd.DataFrame({"dernier_connu": cl["dernier_connu"], "pct_paye": pct,
                                     "ibnr_chain_ladder": cl["ibnr"],
                                     "ibnr_retenu": pd.Series(retenu),
                                     "methode": pd.Series({d["annee_survenance"]: d["methode"] for d in decisions})})
        total = float(sum(retenu.values()))
        self._log("expliquer", f"IBNR retenu {total:,.0f} vs Chain-Ladder seul {ibnr_cl:,.0f} ({(total - ibnr_cl) / ibnr_cl:+.1%}).")
        return {**base, "statut": "attention" if alertes else "ok", "ibnr_retenu_total": total,
                "ibnr_chain_ladder_total": ibnr_cl, "sp_attendu_bf": sp, "erreur_standard_mack": float(err_tot),
                "cv_mack": float(cv), "backtest_erreur_relative": err_rel,
                "alertes": alertes, "decisions": decisions, "journal": self.journal}

    def afficher_rapport(self, sortie: dict):
        print(f"=== {sortie['agent']} — statut : {sortie['statut']} ===")
        if sortie["ibnr_retenu_total"] is None:
            print("Calcul refusé."); [print(" !", a) for a in sortie["alertes"]]; return
        print(f"IBNR retenu : {sortie['ibnr_retenu_total']:,.0f}  |  Chain-Ladder seul : {sortie['ibnr_chain_ladder_total']:,.0f}")
        for d in sortie["decisions"]:
            print(f"  {d['annee_survenance']} : {d['methode']:<22} IBNR {d['ibnr']:>12,.0f}  ({d['raison']})")
        for a in sortie["alertes"]:
            print(" ⚠", a)
