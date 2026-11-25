"""Moteur de calcul : Chain-Ladder, Mack, Bornhuetter-Ferguson, backtest. Il calcule, il ne décide rien."""
import numpy as np
import pandas as pd


class MoteurProvisionnement:
    def __init__(self, donnees: pd.DataFrame):
        d = donnees[["annee_survenance", "annee_developpement", "montant_cumule"]].copy()
        self.triangle = (d.pivot_table(index="annee_survenance", columns="annee_developpement",
                                       values="montant_cumule", aggfunc="last").sort_index().sort_index(axis=1))
        self.facteurs = None
        self.calculer_facteurs()

    # ---------- outils internes
    @property
    def _C(self):
        return self.triangle.values.astype(float)

    @staticmethod
    def _facteurs_de(C):
        m = C.shape[1]
        f = np.ones(m - 1)
        for j in range(m - 1):
            mask = ~np.isnan(C[:, j + 1]) & ~np.isnan(C[:, j])
            s0 = C[mask, j].sum()
            f[j] = C[mask, j + 1].sum() / s0 if mask.any() and s0 > 0 else 1.0
        return f

    @staticmethod
    def _dernier_idx(C):
        return np.array([np.where(~np.isnan(r))[0].max() for r in C])

    # ---------- Étape 3
    def calculer_facteurs(self):
        f = self._facteurs_de(self._C)
        cols = list(self.triangle.columns)
        self.facteurs = {f"{cols[j]}→{cols[j + 1]}": float(f[j]) for j in range(len(f))}
        return self.facteurs

    # ---------- Étape 4 (choc : on augmente (f-1) de `choc`, ex. 0.10 = +10 %)
    def chain_ladder(self, choc: float = 0.0) -> pd.DataFrame:
        C = self._C
        f = self._facteurs_de(C)
        f = 1 + (f - 1) * (1 + choc)
        L = self._dernier_idx(C)
        m = C.shape[1]
        dernier = np.array([C[i, L[i]] for i in range(len(C))])
        cdf = np.array([np.prod(f[L[i]:]) if L[i] < m - 1 else 1.0 for i in range(len(C))])
        ult = dernier * cdf
        return pd.DataFrame({"dernier_connu": dernier, "cdf": cdf, "ultimate": ult, "ibnr": ult - dernier},
                            index=self.triangle.index)

    # ---------- Étape 6 : Mack (1993)
    def mack(self):
        C = self._C
        n, m = C.shape
        f = self._facteurs_de(C)
        L = self._dernier_idx(C)
        sig2 = np.zeros(m - 1)
        S = np.zeros(m - 1)
        for j in range(m - 1):
            mask = ~np.isnan(C[:, j + 1]) & ~np.isnan(C[:, j])
            S[j] = C[mask, j].sum()
            k = mask.sum()
            if k > 1:
                r = C[mask, j + 1] / C[mask, j]
                sig2[j] = (C[mask, j] * (r - f[j]) ** 2).sum() / (k - 1)
            else:
                sig2[j] = np.nan
        if m >= 4 and np.isnan(sig2[-1]):
            a, b = sig2[-2], sig2[-3]
            sig2[-1] = min(a ** 2 / b if b > 0 else a, min(a, b))
        sig2 = np.nan_to_num(sig2, nan=0.0)
        proj = np.full((n, m), np.nan)
        for i in range(n):
            proj[i, L[i]] = C[i, L[i]]
            for j in range(L[i], m - 1):
                proj[i, j + 1] = proj[i, j] * f[j]
        ult = proj[:, -1]
        ibnr = ult - np.array([C[i, L[i]] for i in range(n)])
        rap = sig2 / f ** 2
        mse = np.zeros(n)
        for i in range(n):
            mse[i] = ult[i] ** 2 * sum(rap[j] * (1 / proj[i, j] + 1 / S[j]) for j in range(L[i], m - 1))
        total = mse.sum()
        for i in range(n):
            for k in range(i + 1, n):
                total += 2 * ult[i] * ult[k] * sum(rap[j] / S[j] for j in range(L[i], m - 1))
        err = np.sqrt(mse)
        tab = pd.DataFrame({"ibnr": ibnr, "erreur_std": err, "cv": np.where(ibnr > 0, err / np.where(ibnr == 0, 1, ibnr), np.nan)},
                           index=self.triangle.index)
        return tab, float(np.sqrt(total))

    # ---------- Étape 7 : Bornhuetter-Ferguson
    def bornhuetter_ferguson(self, primes: pd.Series, sp_attendu: float) -> pd.DataFrame:
        cl = self.chain_ladder()
        p = primes.reindex(cl.index)
        part_non_dev = 1 - 1 / cl["cdf"]
        ibnr_bf = p * sp_attendu * part_non_dev
        return pd.DataFrame({"prime": p, "sp_attendu": sp_attendu, "part_non_developpee": part_non_dev,
                             "ibnr_bf": ibnr_bf, "ultimate_bf": cl["dernier_connu"] + ibnr_bf})

    # ---------- Étape 8 : backtest sur la dernière diagonale
    def backtest_derniere_diagonale(self):
        C = self._C.copy()
        L = self._dernier_idx(C)
        n, m = C.shape
        C_red = C.copy()
        lignes = []
        for i in range(n):
            if L[i] >= 1:
                C_red[i, L[i]] = np.nan
        f = self._facteurs_de(C_red)
        for i in range(n):
            if L[i] >= 1:
                prevu = C[i, L[i] - 1] * f[L[i] - 1]
                reel = C[i, L[i]]
                lignes.append({"annee_survenance": self.triangle.index[i], "prevu": prevu, "reel": reel,
                               "erreur": prevu - reel, "erreur_pct": (prevu - reel) / reel if reel else np.nan})
        bt = pd.DataFrame(lignes).set_index("annee_survenance")
        return bt, float(bt["erreur"].abs().mean()) if len(bt) else 0.0
