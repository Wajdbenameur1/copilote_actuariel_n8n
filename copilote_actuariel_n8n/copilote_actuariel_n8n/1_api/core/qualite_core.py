# AUTO-GÉNÉRÉ depuis agent_qualite_v6.ipynb (build_modules.py) - ne pas éditer à la main
# 0. Chargement multi-format + détection automatique des colonnes
import os, re, unicodedata, difflib
import numpy as np, pandas as pd
try:
    from IPython.display import display
except Exception:
    display = print

FICHIER = globals().get("FICHIER_IMPORTE") or "ppauto_pos98-07.csv"   # fichier importé (§0) ou fichier par défaut
GRCODE  = 7080 #est le code de l’assureur à analyser, car ce jeu de données contient plusieurs compagnies.
SORTIE  = "sortie_agent_qualite"
MODE_INTERACTIF = True     #l'agent pose des questions False, il applique POLITIQUE sans rien demander.

# --- dictionnaire de synonymes (canonique -> alias normalisés) ---
SYNONYMES = {
 "AccidentYear":     ["accidentyear","ay","survenance","anneesurvenance","anneedesurvenance",
                      "origin","origine","underwritingyear","anneesouscription","bookyear",
                      "anneecomptable","year"],
 "DevelopmentYear":  ["developmentyear","dy","anneedeveloppement","devyear","calendaryear",
                      "anneecalendrier","evalyear"],
 "DevelopmentLag":   ["developmentlag","lag","age","maturity","retard","mois","trimestre","period",
                      "periode","developmentperiod","devlag","duree"],
 "Paid":             ["paid","paids","paidloss","paidlosses","cumpaidloss","cumpaid","cumpaidlosses",
                      "paidamount","paie","paye","payecumule","cumulpaye","reglements","reglement",
                      "reglementcumule","sinistrespayes","montantpaye","paiements","payments",
                      "claimspaid","paidclaims"],
 "Incurred":         ["incurred","incurredloss","incurredlosses","incurloss","incurredamt","inc",
                      "encouru","cumulencouru","encours","sinistres","sinistre","caseoutstanding",
                      "casereserve","casereserves","montantsinistre","incurredlossestotal"],
 "GRCODE":           ["grcode","code","codeassureur","companycode","entity","id","identifiant"],
 "GRNAME":           ["grname","name","assureur","compagnie","company","raisonsociale","entityname"],
 "PremDIR":          ["earnedpremdir","premdir","premiums","premium","prime","primes","primeacquise",
                      "primesacquises","earnedpremium","ep","primesemises"],
 "PremCeded":        ["earnedpremceded","premceded","ceded","cession","primescedees","cedee"],
 "PremNet":          ["earnedpremnet","premnet","primenet","primesnettes"],
 "Bulk":             ["bulkloss","bulk","ajustement","ajustementcollectif","ibnrbulk"],
}
#pour trvailler sur des colonnes varibles pas fixe

def _cle(c):
    c = unicodedata.normalize("NFKD", str(c)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", c)
    #Elle supprime les accents (unicodedata), met en minuscules et retire tout sauf lettres et chiffres.
    #Exemple : "Règlements cumulés" devient "reglementscumules".

def _correspondance(col, seuil=0.82):
    """Retourne le nom canonique d'une colonne, ou None."""
    c = _cle(col)
    if not c or c.startswith("unnamed"): return None
    for canon, alias in SYNONYMES.items():
        if c in alias or _cle(canon) == c: return canon
    for canon, alias in SYNONYMES.items():          # "Retard (mois)" -> retardmois, "Règlements cumulés" -> reglementscumules
        for a in alias:
            if len(a) >= 4 and (c.startswith(a) or c.endswith(a)): return canon
    toutes = [a for alias in SYNONYMES.values() for a in alias] + [_cle(k) for k in SYNONYMES]
    proches = difflib.get_close_matches(c, toutes, n=1, cutoff=seuil)
    if proches:
        p = proches[0]
        for canon, alias in SYNONYMES.items():
            if p in alias or _cle(canon) == p: return canon
    return None
#comparer le nom de colonne avec dictionnaire par correspndance exacte ou verifier prefixe ou suffixe ou eliminer les fautes de frappes
#taux de correspondance et taux de correspondance doit depasser le 82%
def _stats_colonne(serie):
    """Calcule des indices statistiques simples pour aider a deviner le role d'une colonne numerique."""
    s = pd.to_numeric(serie, errors="coerce").dropna()
    if s.empty:
        return None
    return dict(
        n=len(s),
        min=s.min(), max=s.max(),
        moyenne=s.mean(),
        entier=bool((s == s.round()).all()),
        valeurs_uniques=s.nunique(),
        toujours_positif=bool((s >= 0).all()),
        plage_annee=bool(1900 <= s.min() <= 2100 and 1900 <= s.max() <= 2100),
        petite_plage=bool(s.max() - s.min() < 200),
    )
    # décrire le contenu brut d'une colonne avec des chiffres simples

def _suggestion_par_contenu(serie, canon_candidats):
    """Retourne le canon le plus plausible parmi canon_candidats, a partir du CONTENU (indice, pas decision)."""
    st = _stats_colonne(serie)
    if st is None:
        return None, "colonne non numerique ou vide : aucun indice de contenu"

    scores = {}
    if "AccidentYear" in canon_candidats or "DevelopmentYear" in canon_candidats:
        if st["plage_annee"] and st["entier"]:
            for c in ("AccidentYear", "DevelopmentYear"):
                if c in canon_candidats:
                    scores[c] = scores.get(c, 0) + 2
    if "DevelopmentLag" in canon_candidats:
        if st["entier"] and st["toujours_positif"] and st["petite_plage"] and not st["plage_annee"]:
            scores["DevelopmentLag"] = scores.get("DevelopmentLag", 0) + 2
    if "Paid" in canon_candidats or "Incurred" in canon_candidats:
        if st["toujours_positif"] and not st["plage_annee"] and st["max"] > 1000:
            for c in ("Paid", "Incurred"):
                if c in canon_candidats:
                    scores[c] = scores.get(c, 0) + 1

    if not scores:
        return None, "aucun indice de contenu decisif"
    meilleur = max(scores, key=scores.get)
    return meilleur, f"indices de contenu : {st}"
    #Pour _suggestion_par_contenu, son rôle est d’interpréter les indices fournis par _stats_colonne et de proposer le nom canonique
def normaliser(df, seuil=0.82, verbose=True, mode_interactif=None):
    """
    Renomme les colonnes vers les noms canoniques, en 3 etapes :
      1. Dictionnaire de synonymes sur le NOM (_correspondance)
      2. Si conflit ou nom non reconnu : indice statistique sur le CONTENU (suggestion, jamais automatique)
      3. Confirmation / decision finale par l'utilisateur (MODE_INTERACTIF)
    """
    global MODE_INTERACTIF
    interactif = MODE_INTERACTIF if mode_interactif is None else mode_interactif

    ren, inconnues, conflits = {}, [], []
    candidats = {}

    for c in df.columns:
        canon = _correspondance(c, seuil)
        if canon is None:
            inconnues.append(c)
            continue
        candidats.setdefault(canon, []).append(c)

    canons_cibles = ["AccidentYear", "DevelopmentYear", "DevelopmentLag", "Paid", "Incurred"]
    manquants = [c for c in canons_cibles if c not in candidats]
    suggestions_contenu = {}
    for col in list(inconnues):
        if manquants:
            suggestion, raison = _suggestion_par_contenu(df[col], manquants)
            if suggestion:
                suggestions_contenu[col] = (suggestion, raison)

    for canon, cols in candidats.items():
        if len(cols) == 1:
            ren[cols[0]] = canon
            continue

        if verbose:
            print(f"Conflit detecte : {cols} correspondent toutes a '{canon}'.")

        indices = {}
        for col in cols:
            st = _stats_colonne(df[col])
            indices[col] = st
            if verbose and st is not None:
                print(f"  indice de contenu pour '{col}' : {st}")

        if interactif:
            garde = None
            for col in cols:
                rep = input(
                    f"La colonne '{col}' correspond a '{canon}'. "
                    f"Est-ce la bonne colonne a garder sous ce nom ? (o/n) : "
                ).strip().lower()
                if rep == "o" and garde is None:
                    garde = col
                    ren[col] = canon
                else:
                    info = input(
                        f"Quelle information represente '{col}' ? "
                        f"(laisser vide pour l'ignorer) : "
                    ).strip()
                    if info:
                        nom_libre = canon + "_" + re.sub(r"[^A-Za-z0-9]", "", info)[:20]
                        ren[col] = nom_libre
                        conflits.append(dict(colonne=col, canon_dispute=canon,
                                              decision=nom_libre, info=info,
                                              indice_contenu=indices.get(col)))
                    else:
                        inconnues.append(col)
                        conflits.append(dict(colonne=col, canon_dispute=canon,
                                              decision="ignoree", info=None,
                                              indice_contenu=indices.get(col)))
            if garde is None and cols:
                ren.setdefault(cols[0], canon)
        else:
            ren[cols[0]] = canon
            for col in cols[1:]:
                inconnues.append(col)
                conflits.append(dict(colonne=col, canon_dispute=canon,
                                      decision="ignoree (mode non interactif)", info=None,
                                      indice_contenu=indices.get(col)))

    for col, (suggestion, raison) in suggestions_contenu.items():
        if col in ren or col not in inconnues:
            continue
        if interactif:
            rep = input(
                f"La colonne '{col}' n'a pas ete reconnue par son nom, mais son contenu "
                f"ressemble a '{suggestion}' ({raison}).\n"
                f"Voulez-vous la renommer en '{suggestion}' ? (o/n) : "
            ).strip().lower()
            if rep == "o":
                ren[col] = suggestion
                inconnues.remove(col)
                conflits.append(dict(colonne=col, canon_dispute=suggestion,
                                      decision=suggestion, info="confirmee par contenu",
                                      indice_contenu=raison))
            else:
                conflits.append(dict(colonne=col, canon_dispute=suggestion,
                                      decision="refusee par l'utilisateur", info=None,
                                      indice_contenu=raison))
        elif verbose:
            print(f"Suggestion (non appliquee, mode non interactif) : '{col}' -> '{suggestion}' ({raison})")

    out = df.rename(columns=ren)

    if "DevelopmentLag" not in out and {"AccidentYear", "DevelopmentYear"} <= set(out.columns):
        out["DevelopmentLag"] = out.DevelopmentYear - out.AccidentYear + 1
        if verbose:
            print("DevelopmentLag infere = DevelopmentYear - AccidentYear + 1")

    manquantes = {"AccidentYear", "DevelopmentLag"} - set(out.columns)
    if manquantes:
        raise ValueError("Colonnes non detectees : %s - colonnes du fichier : %s"
                         % (sorted(manquantes), list(df.columns)))

    absents = {"Paid", "Incurred"} - set(out.columns)
    if absents:
        raise ValueError("Colonnes de montants non detectees : %s.\nColonnes du fichier : %s\n"
                         "-> Verifiez que vous avez importe le bon fichier de DONNEES (colonnes paye et encouru), "
                         "pas le fichier de corrige ni un autre tableau." % (sorted(absents), list(df.columns)))

    if verbose:
        print("Correspondances detectees :", ren or "(aucune)")
        if inconnues:
            print("Colonnes ignorees :", inconnues)
        if conflits:
            print("Conflits / decisions de contenu :", conflits)

    out.attrs["conflits_normalisation"] = conflits
    return out
    #D'abord, elle utilise le dictionnaire de synonymes sur le nom de chaque colonne, via `_correspondance`, pour trouver une correspondance directe. Ensuite, pour les colonnes toujours non reconnues après cette étape, elle appelle `_suggestion_par_contenu` pour voir si leur contenu statistique ressemble à un des noms canoniques encore manquants. Enfin, en mode interactif, elle pose la question à l'utilisateur pour confirmer chaque conflit détecté sur les noms, et aussi chaque suggestion faite à partir du contenu, avant de renommer quoi que ce soit définitivement.
def charger_fichier(chemin):
    """Charge .csv / .xlsx / .xls / .pdf (premier tableau pertinent d'un PDF)."""
    ext = os.path.splitext(chemin)[1].lower()
    if ext == ".csv": return pd.read_csv(chemin, encoding="utf-8-sig")
    if ext in (".xlsx", ".xls"): return pd.read_excel(chemin)
    if ext == ".pdf":
        try: import pdfplumber
        except ImportError:                                          # installation automatique (Colab / Jupyter)
            import subprocess, sys
            print("Module pdfplumber absent : installation en cours...")
            subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "pdfplumber"])
            import pdfplumber
        tabs = []
        with pdfplumber.open(chemin) as pdf:
            for pg in pdf.pages:
                for t in (pg.extract_tables() or []):
                    if t and len(t) > 1: tabs.append(t)
        if not tabs: raise ValueError("Aucun tableau détecté dans le PDF")
        # on garde les tableaux ayant la largeur dominante (le tableau de données, réparti sur plusieurs pages)
        poids = {}
        for t in tabs: poids[len(t[0])] = poids.get(len(t[0]), 0) + len(t)
        ncol = max(poids, key=poids.get)
        tabs = [t for t in tabs if len(t[0]) == ncol]
        nettoyer = lambda x: re.sub(r"\s+", " ", str(x if x is not None else "")).strip()
        entete = [nettoyer(x) for x in tabs[0][0]]
        lignes = [[nettoyer(x) for x in r] for t in tabs for r in t]
        lignes = [r for r in lignes if r != entete]                 # en-têtes répétés à chaque page
        df = pd.DataFrame(lignes, columns=entete).replace("", np.nan)
        for c in df.columns:                                        # conversion numérique tolérante (espaces, virgule décimale, signe −)
            txt = df[c].astype("string").str.replace("\u00a0", "", regex=False).str.replace(" ", "", regex=False)
            txt = txt.str.replace("\u2212", "-", regex=False).str.replace(",", ".", regex=False)
            num = pd.to_numeric(txt, errors="coerce")
            if df[c].notna().sum() and num.notna().sum() >= 0.8 * df[c].notna().sum(): df[c] = num
        return df.dropna(how="all").reset_index(drop=True)
    raise ValueError("Format non supporté : " + ext)



# L'agent EXPLIQUE d'abord chaque cas en langage naturel (ce qu'il a remarqué, la ligne concernée,
# ce que donnerait chaque traitement, chiffres à l'appui), PUIS pose la question à l'actuaire.
# Entrée vide (ou MODE_INTERACTIF=False) -> défaut de POLITIQUE.
# L'actuaire peut répondre par le numéro ou le nom, et demander d'appliquer
# son choix à tous les cas similaires (mémorisé dans MEMO ; ces cas ne sont alors plus ré-expliqués).
import textwrap
import numpy as np, pandas as pd
MEMO = {}

# Description des traitements propres à une règle (les traitements d'imputation sont décrits dans DESCRIPTION).
DESC_REGLE = {
    ("extremes", "conserver"): "garde le facteur tel quel (il pèse pleinement dans le facteur de la colonne)",
    ("extremes", "exclure"): "ignore ce facteur dans le calcul du facteur de la colonne",
    ("extremes", "winsoriser"): "ramène le facteur à la borne de la plage normale (on écrête sans supprimer)",
    ("extremes", "mediane"): "remplace le facteur par le facteur typique (médiane) de ce retard",
    ("paye_decroissant", "signaler"): "garde la valeur telle quelle et la note dans le journal",
    ("paye_decroissant", "plancher"): "remonte le payé au niveau du retard précédent (un cumul ne peut pas baisser)",
    ("paye_sup_encouru", "signaler"): "garde les deux valeurs telles quelles et le note dans le journal",
    ("paye_sup_encouru", "aligner"): "relève l'encouru au niveau du payé (encouru >= payé)",
}

def _fmt(x, d=0):
    """Nombre lisible : 1 234 567 (espace comme séparateur de milliers)."""
    if x is None or (isinstance(x, float) and np.isnan(x)): return "n/a"
    return format(float(x), ",.%df" % d).replace(",", " ")

def _ligne_texte(t, obs, i, j, fenetre=2):
    """La ligne d'une survenance autour de la case (i, j), une valeur par ligne de texte."""
    out = []
    for k in range(max(0, j - fenetre), min(t.shape[1], j + fenetre + 1)):
        v = t.iloc[i, k]
        s = "(période future, non observée)" if not obs.iloc[i, k] else ("manquant" if pd.isna(v) else _fmt(v))
        out.append("retard %-3s : %15s%s" % (t.columns[k], s, "    ◄ ICI" if k == j else ""))
    return "\n    ".join(out)

def _autres_texte(t, i, j):
    """Situe la valeur par rapport aux autres survenances au même retard."""
    col = t.iloc[:, j].drop(t.index[i]).dropna(); col = col[col >= 0]
    if col.empty: return "aucune autre survenance n'est observée à ce retard"
    return "les autres survenances à ce retard vont de %s à %s (médiane %s)" % (
        _fmt(col.min()), _fmt(col.max()), _fmt(col.median()))

def _sim_imputation(t, ref, i, j, obs, choix, v0=None):
    """Valeur que prendrait la case avec chacun des traitements d'imputation (sans rien modifier)."""
    sim = {}
    for ch in choix:
        if ch == "rejeter": sim[ch] = "le traitement s'arrête : le fichier est renvoyé pour correction"; continue
        try:
            if ch == "zero": v = 0.0
            elif ch == "valeur_absolue": v = abs(v0)
            else: v = imputer(t, ref, i, j, ch, obs)[0]
            sim[ch] = "la case vaudrait %s" % _fmt(v)
        except Exception:
            sim[ch] = "non calculable pour cette case"
    return sim

def _afficher_decision(regle, contexte, choix, defaut, detail):
    print("\n" + "═" * 78); print("▶ DÉTECTION — " + contexte); print("═" * 78)
    try: expl, ligne, sim = detail() if detail else (None, None, {})
    except Exception as e: expl, ligne, sim = None, None, {}
    if expl:
        print("\nCE QUE L'AGENT A REMARQUÉ")
        for para in ([expl] if isinstance(expl, str) else expl):
            print(textwrap.fill(para, 78, initial_indent="  ", subsequent_indent="  ")); print()
    if ligne: print("LA LIGNE CONCERNÉE\n    " + ligne + "\n")
    print("LES TRAITEMENTS POSSIBLES" + (" ET LEUR EFFET" if sim else ""))
    desc_imput = globals().get("DESCRIPTION", {})
    for k, c in enumerate(choix):
        d = DESC_REGLE.get((regle, c)) or desc_imput.get(c, "")
        print("  [%d] %s%s" % (k + 1, c, "   ← défaut de la politique" if c == defaut else ""))
        if d: print(textwrap.fill("• " + d, 78, initial_indent="        ", subsequent_indent="          "))
        if sim.get(c): print(textwrap.fill("→ " + sim[c], 78, initial_indent="        ", subsequent_indent="          "))

def questionner_actuaire(regle, contexte, choix, defaut, detail=None):
    """detail : fonction sans argument qui renvoie (explication, ligne, effets_par_choix) ; appelée seulement si on affiche."""
    if not MODE_INTERACTIF: return defaut
    if regle in MEMO: return MEMO[regle]
    _afficher_decision(regle, contexte, choix, defaut, detail)
    try:
        rep = input("\nVotre choix (numéro ou nom, Entrée = %s) : " % defaut).strip().lower()
    except (EOFError, KeyboardInterrupt):
        print("  → session non interactive, défaut appliqué :", defaut); return defaut
    choix_l = [c.lower() for c in choix]
    if rep.isdigit() and 1 <= int(rep) <= len(choix): c = choix[int(rep) - 1]
    elif rep in choix_l: c = choix[choix_l.index(rep)]
    else: c = defaut
    try:
        if input("  Appliquer « %s » à tous les cas similaires (même règle) ? [o/N] : " % c).strip().lower().startswith("o"):
            MEMO[regle] = c
    except (EOFError, KeyboardInterrupt): pass
    return c


POLITIQUE = dict(
    manquants="facteur_pondere",   # interpolation | facteur_pondere | facteur_median | valeur_precedente | mediane_colonne | moyenne_colonne | rejeter
    extremes="winsoriser",         # conserver | exclure | winsoriser | mediane
    seuil_z=4.0,                   # seuil du score robuste sur les log-facteurs
    negatifs="facteur_pondere",    # rejeter | zero | valeur_absolue | valeur_precedente | interpolation | facteur_pondere | facteur_median | mediane_colonne | moyenne_colonne
    paye_decroissant="signaler",   # signaler | plancher
    paye_sup_encouru="signaler",   # signaler | aligner
)

import numpy as np, pandas as pd

CHOIX = dict(
    manquants=["interpolation", "facteur_pondere", "facteur_median", "valeur_precedente", "mediane_colonne", "moyenne_colonne", "rejeter"],
    extremes=["conserver", "exclure", "winsoriser", "mediane"],
    negatifs=["rejeter", "zero", "valeur_absolue", "valeur_precedente", "interpolation", "facteur_pondere",
              "facteur_median", "mediane_colonne", "moyenne_colonne"],
    paye_decroissant=["signaler", "plancher"], paye_sup_encouru=["signaler", "aligner"])
#**`CHOIX`** est un dictionnaire qui liste, pour chaque type de problème dans `POLITIQUE`, toutes les options valides.
DESCRIPTION = dict(   # rappel affiché dans la documentation
    rejeter="arrêt : le fichier est renvoyé pour correction", zero="remplace par 0",
    valeur_absolue="|valeur| (erreur de signe probable)", valeur_precedente="reprend la valeur du retard précédent (report)",
    interpolation="interpolation log-linéaire entre les valeurs voisines de la ligne",
    facteur_pondere="valeur précédente × facteur de développement pondéré (Chain-Ladder) de la colonne",
    facteur_median="valeur précédente × facteur de développement médian de la colonne",
    mediane_colonne="médiane des autres survenances au même retard (⚠ ignore les différences de volume)",
    moyenne_colonne="moyenne des autres survenances au même retard (⚠ ignore les différences de volume)")
#**`DESCRIPTION`** est un second dictionnaire, purement informatif, qui associe à chaque valeur d'option une phrase d'explication en français.
def valider_politique(p):
    for k, ok in CHOIX.items():
        if p[k] not in ok: raise ValueError("Politique '%s'=%r invalide, choix : %s" % (k, p[k], ok))
#`valider_politique` vérifie que le dictionnaire `POLITIQUE` donné ne contient que des valeurs autorisées, en le comparant à `CHOIX`
# --- outils triangles
def construire_triangle(df, col, annee_eval):
    t = df.pivot(index="AccidentYear", columns="DevelopmentLag", values=col).astype(float)
    for ay in t.index:
        for l in t.columns:
            if ay + l - 1 > annee_eval: t.loc[ay, l] = np.nan   # futur : vide par construction
    return t
#`construire_triangle` transforme les données ligne par ligne, une ligne par survenance et par retard, en un véritable **triangle de sinistres**, avec les années de survenance en lignes et les retards de développement en colonnes.

def observe(t, annee_eval):
    m = pd.DataFrame(False, index=t.index, columns=t.columns)
    for ay in t.index:
        for l in t.columns: m.loc[ay, l] = ay + l - 1 <= annee_eval
    return m
#`observe` construit un **masque booléen** de la même forme que le triangle, qui indique quelles cases correspondent à des données réellement observées, et lesquelles correspondent au futur.
def facteurs(t, masque_exclu=None):
    f = (t.shift(-1, axis=1) / t.where(t > 0)).iloc[:, :-1]
    if masque_exclu is not None: f = f.mask(masque_exclu.reindex_like(f).fillna(False))
    return f
#calcule de facteur de developpement individuels
def facteur_col(t, j, methode="pondere"):
    a, b = t.iloc[:, j], t.iloc[:, j + 1]
    ok = a.notna() & b.notna() & (a > 0)
    if ok.sum() == 0: return np.nan
    return b[ok].sum() / a[ok].sum() if methode == "pondere" else float((b[ok] / a[ok]).median())
    #facteur de developpement de colonne

# --- 3a. anomalies de valeurs : l'agent QUESTIONNE l'actuaire pour chaque cas
def _detail_negatif(nom, t, base, obs, i, j, v0):
    def f():
        a, c = t.index[i], t.columns[j]
        expl = ["Dans le triangle %s, le montant cumulé de la survenance %s au retard %s est NÉGATIF : %s. "
                "Un cumul de sinistres ne devrait normalement pas passer sous zéro. Causes fréquentes : erreur de signe "
                "à la saisie, récupération ou recours enregistré en trop, ou correction comptable non répercutée." % (nom, a, c, _fmt(v0)),
                "Pour situer : %s." % _autres_texte(base, i, j)]
        return expl, _ligne_texte(t, obs, i, j), _sim_imputation(base, base, i, j, obs, CHOIX["negatifs"], v0)
    return f
#elle retourne une fonction `f` qui, quand on l'appelle, construit trois choses : d'abord un texte d'explication en français qui dit où se trouve l'anomalie, la survenance et le retard concernés, le montant négatif, et qui rappelle les causes fréquentes comme une erreur de signe ou un recours mal enregistré. Ensuite elle affiche le contexte des valeurs voisines pour que l'actuaire puisse comparer. Et enfin elle simule ce que donnerait chacune des méthodes d'imputation possibles pour les négatifs, afin que l'actuaire voie l'effet de chaque choix avant de décider.
def _detail_decroissant(paye, obs, i, j):
    def f():
        ay, c, cp = paye.index[i], paye.columns[j], paye.columns[j-1]
        p0, p1 = float(paye.iloc[i, j-1]), float(paye.iloc[i, j])
        pct = 100 * (p0 - p1) / p0 if p0 else float("nan")
        expl = ["Le payé cumulé de la survenance %s BAISSE entre le retard %s (%s) et le retard %s (%s) : "
                "perte de %s, soit %.1f %% du niveau précédent. Un cumul de paiements ne devrait que croître. "
                "Causes possibles : remboursement ou recours imputé sur les paiements, erreur de saisie, changement de périmètre." % (
                ay, cp, _fmt(p0), c, _fmt(p1), _fmt(p0 - p1), pct),
                "Si on laisse cette baisse telle quelle, le facteur de développement de ce couple de retards sera inférieur à 1 (%.3f), "
                "ce qui tire vers le bas les facteurs de la colonne et donc l'ultime." % (p1 / p0 if p0 else float("nan"))]
        sim = {"signaler": "le payé reste à %s (la baisse subsiste, facteur %.3f)" % (_fmt(p1), p1 / p0 if p0 else float("nan")),
               "plancher": "le payé est remonté à %s (facteur = 1.000 pour ce couple)" % _fmt(p0)}
        return expl, _ligne_texte(paye, obs, i, j), sim
    return f

def _detail_paye_sup_enc(paye, enc, obs, i, j):
    def f():
        ay, c = paye.index[i], paye.columns[j]
        p, e = float(paye.iloc[i, j]), float(enc.iloc[i, j])
        pct = 100 * (p - e) / e if e > 0 else float("nan")
        expl = ["Pour la survenance %s au retard %s, le PAYÉ (%s) dépasse l'ENCOURU (%s), soit un excès de %s (%.1f %%). "
                "L'encouru est le payé plus les provisions dossier/dossier : il devrait toujours être supérieur ou égal au payé. "
                "Causes possibles : provisions dossier/dossier insuffisantes ou non mises à jour, erreur de saisie dans l'un des deux triangles." % (
                ay, c, _fmt(p), _fmt(e), _fmt(p - e), pct),
                "Cette incohérence fausse les ratios payé/encouru et peut fausser toute méthode utilisant l'encouru."]
        sim = {"signaler": "l'encouru reste à %s (incohérence conservée, notée dans le journal)" % _fmt(e),
               "aligner": "l'encouru est relevé à %s (= payé)" % _fmt(p)}
        ligne = "Payé    : %s\n    Encouru : %s" % (_fmt(p), _fmt(e))
        return expl, ligne, sim
    return f

def traiter_anomalies(paye, enc, obs, pol, journal):
    for nom, t in (("Paye", paye), ("Encouru", enc)):
        neg = [(i, j) for i in range(t.shape[0]) for j in range(t.shape[1])
               if obs.iloc[i, j] and pd.notna(t.iloc[i, j]) and t.iloc[i, j] < 0]
        if not neg: continue
        base = t.where(~((t < 0) & obs))          # copie sans négatifs : référence des imputations
        for i, j in sorted(neg, key=lambda x: (x[1], x[0])):
            a, c, v0 = t.index[i], t.columns[j], float(t.iloc[i, j])
            ctx = "%s négatif (survenance %s, retard %s) = %s" % (nom, a, c, format(v0, ",.0f"))
            choix = questionner_actuaire("negatifs", ctx, CHOIX["negatifs"], pol["negatifs"],
                                         _detail_negatif(nom, t, base, obs, i, j, v0))
            if choix == "rejeter":
                raise ValueError("Valeur négative en %s (%s,%s) : rejet choisi par l'actuaire" % (nom, a, c))
            if choix == "zero": val, regle = 0.0, "mis à zéro"
            elif choix == "valeur_absolue": val, regle = abs(v0), "valeur absolue"
            else: val, regle = imputer(base, base, i, j, choix, obs)
            journal.append(dict(triangle=nom, survenance=int(a), retard=int(c), avant=v0, apres=round(float(val), 2),
                                regle="NEGATIF -> " + regle, choix_actuaire=choix))
            t.iloc[i, j] = val; base.iloc[i, j] = val
    for i, ay in enumerate(paye.index):                                   # payé cumulé décroissant
        for j in range(1, paye.shape[1]):
            p0, p1 = paye.iloc[i, j-1], paye.iloc[i, j]
            if obs.iloc[i, j] and pd.notna(p0) and pd.notna(p1) and p1 < p0:
                ctx = "payé cumulé décroissant (survenance %s, retard %s) : %s < %s" % (
                    ay, paye.columns[j], format(p1, ",.0f"), format(p0, ",.0f"))
                choix = questionner_actuaire("paye_decroissant", ctx, CHOIX["paye_decroissant"],
                                             pol["paye_decroissant"], _detail_decroissant(paye, obs, i, j))
                rec = dict(triangle="Paye", survenance=int(ay), retard=int(paye.columns[j]), avant=float(p1),
                           choix_actuaire=choix, regle="PAYE_DECROISSANT")
                if choix == "plancher": paye.iloc[i, j] = p0; rec["apres"] = float(p0)
                else: rec["apres"] = float(p1)
                journal.append(rec)
    for i, ay in enumerate(paye.index):                                   # payé > encouru
        for j in range(paye.shape[1]):
            p, e = paye.iloc[i, j], enc.iloc[i, j]
            if obs.iloc[i, j] and pd.notna(p) and pd.notna(e) and p > e * 1.0001:
                ctx = "payé > encouru (survenance %s, retard %s) : %s > %s" % (
                    ay, paye.columns[j], format(p, ",.0f"), format(e, ",.0f"))
                choix = questionner_actuaire("paye_sup_encouru", ctx, CHOIX["paye_sup_encouru"],
                                             pol["paye_sup_encouru"], _detail_paye_sup_enc(paye, enc, obs, i, j))
                rec = dict(triangle="Encouru", survenance=int(ay), retard=int(paye.columns[j]), avant=float(e),
                           choix_actuaire=choix, regle="PAYE_SUP_ENCOURU")
                if choix == "aligner": enc.iloc[i, j] = p; rec["apres"] = float(p)
                else: rec["apres"] = float(e)
                journal.append(rec)

# --- 3b. imputation (partagée par les négatifs et les manquants) + valeurs manquantes
def imputer(t, ref, i, j, methode, obs):
    """Valeur de remplacement pour la cellule (i, j). t : triangle courant ; ref : triangle de référence (facteurs, colonnes)."""
    gauche = t.iloc[i, :j].dropna(); droite = t.iloc[i, j+1:][obs.iloc[i, j+1:]].dropna()
    if methode == "interpolation" and len(gauche) and len(droite) and gauche.iloc[-1] > 0 and droite.iloc[0] > 0:
        jg, jd = t.columns.get_loc(gauche.index[-1]), t.columns.get_loc(droite.index[0])
        w = (j - jg) / (jd - jg)
        return float(np.exp((1-w)*np.log(gauche.iloc[-1]) + w*np.log(droite.iloc[0]))), "interpolation log-linéaire"
    if methode == "valeur_precedente" and len(gauche):
        return float(gauche.iloc[-1]), "valeur précédente (report)"
    if methode in ("mediane_colonne", "moyenne_colonne"):
        col = ref.iloc[:, j].drop(ref.index[i]).dropna(); col = col[col >= 0]
        if len(col):
            return (float(col.median()), "médiane de la colonne") if methode == "mediane_colonne" else (float(col.mean()), "moyenne de la colonne")
    if j > 0 and pd.notna(t.iloc[i, j-1]):
        m = "median" if methode == "facteur_median" else "pondere"
        f = facteur_col(ref, j-1, m)
        if np.isnan(f): raise ValueError("Imputation impossible (%s,%s) : aucun facteur disponible" % (t.index[i], t.columns[j]))
        return float(t.iloc[i, j-1] * f), "facteur %s col.%s->%s" % (m, t.columns[j-1], t.columns[j])
    col = ref.iloc[:, j].drop(ref.index[i]).dropna(); col = col[col >= 0]
    if col.empty: raise ValueError("Imputation impossible (%s,%s)" % (t.index[i], t.columns[j]))
    return float(col.median()), "médiane de la colonne"

def _detail_manquant(t, ref, nom, obs, i, j):
    def f():
        ay, lag = t.index[i], t.columns[j]
        expl = ["Dans le triangle %s, la case de la survenance %s au retard %s est VIDE alors que cette période est déjà "
                "observée (l'année d'évaluation est atteinte). Il faut estimer une valeur de remplacement pour pouvoir "
                "calculer les facteurs de développement." % (nom, ay, lag),
                "Pour situer : %s." % _autres_texte(ref, i, j)]
        return expl, _ligne_texte(t, obs, i, j), _sim_imputation(t, ref, i, j, obs, CHOIX["manquants"])
    return f
#Cette fonction prépare l'explication donnée à l'actuaire quand une case du triangle est vide alors qu'elle devrait déjà être observée, c'est-à-dire que l'année d'évaluation est atteinte pour cette survenance et ce retard, mais qu'il n'y a pas de valeur.
def traiter_manquants(t, nom, obs, pol, journal):
    trous = [(i, j) for i in range(t.shape[0]) for j in range(t.shape[1]) if obs.iloc[i, j] and pd.isna(t.iloc[i, j])]
    if not trous: return
    ref = t.copy()                       # facteurs estimés sur les données observées, avant imputation
    for i, j in sorted(trous, key=lambda x: (x[1], x[0])):
        ay, lag = t.index[i], t.columns[j]
        ctx = "valeur manquante dans %s (survenance %s, retard %s)" % (nom, ay, lag)
        methode = questionner_actuaire("manquants", ctx, CHOIX["manquants"], pol["manquants"],
                                       _detail_manquant(t, ref, nom, obs, i, j))
        if methode == "rejeter":
            raise ValueError("%d valeurs manquantes dans %s : rejet choisi par l'actuaire" % (len(trous), nom))
        val, regle = imputer(t, ref, i, j, methode, obs)
        journal.append(dict(triangle=nom, survenance=int(ay), retard=int(lag), avant=None, apres=round(val, 2),
                            regle="MANQUANT -> " + regle, choix_actuaire=methode))
        t.iloc[i, j] = val


# --- 3c. valeurs extrêmes (sur les facteurs) : l'agent QUESTIONNE l'actuaire pour chaque extrême
def _detail_extreme(t, obs, i, j, fac, z, med, mad, seuil, lim, fmed):
    def f():
        ay, lag, nxt = t.index[i], t.columns[j], t.columns[j+1]
        x0, x1 = float(t.iloc[i, j]), float(t.iloc[i, j+1])
        lo, hi = float(np.exp(med - seuil * mad)), float(np.exp(med + seuil * mad))
        ecart = 100 * (fac / fmed - 1)
        sens = "plus ÉLEVÉ" if fac > fmed else "plus FAIBLE"
        if abs(ecart) < 15:
            ampleur = ("Il est %s que la médiane de seulement %.1f %%, mais les autres survenances sont très groupées à ce retard : "
                       "cet écart, même modeste en valeur, est atypique pour ce retard (score z = %.1f, seuil %.1f)." % (sens, abs(ecart), z, seuil))
        else:
            ampleur = ("Il est %s que la médiane (%.1f fois la médiane ; score z = %.1f, seuil %.1f). "
                       "Cela peut venir d'un règlement exceptionnel (gros sinistre), d'une erreur de saisie ou d'un changement de portefeuille." % (
                       sens, fac / fmed, z, seuil))
        expl = ["Le facteur de développement mesure de combien le payé cumulé est multiplié d'un retard au suivant. "
                "Pour la survenance %s, le payé passe de %s (retard %s) à %s (retard %s) : facteur = %.4f." % (
                ay, _fmt(x0), lag, _fmt(x1), nxt, fac),
                "Pour ce retard, les autres survenances ont un facteur typique (médiane) de %.4f, avec une plage normale "
                "d'environ [%.4f ; %.4f]. %s" % (fmed, lo, hi, ampleur)]
        def avec(v):
            t2 = t.copy(); t2.iloc[i, j+1] = v; return facteur_col(t2, j, "pondere")
        base_f = facteur_col(t, j, "pondere")
        eff = lambda v, txt: "%s : le facteur pondéré de la colonne %s→%s passe de %.4f à %.4f" % (txt, lag, nxt, base_f, v)
        sim = {"conserver": "le facteur reste %.4f ; le facteur pondéré de la colonne %s→%s reste %.4f" % (fac, lag, nxt, base_f),
               "exclure": eff(avec(np.nan), "facteur ignoré"),
               "winsoriser": eff(avec(x0 * lim), "facteur ramené à %.4f" % lim),
               "mediane": eff(avec(x0 * fmed), "facteur remplacé par %.4f" % fmed)}
        return expl, _ligne_texte(t, obs, i, j, fenetre=1), sim
    return f

def traiter_extremes(t, obs, pol, journal, nom="Paye"):
    f = facteurs(t)
    f = f.where(obs.reindex_like(f) & obs.shift(-1, axis=1).iloc[:, :-1].reindex_like(f).fillna(False))
    exclu = pd.DataFrame(False, index=f.index, columns=f.columns); f_corr = f.copy()
    for lag in f.columns:
        r = f[lag].dropna(); r = r[r > 0]
        if len(r) < 4: continue
        lr = np.log(r); med = lr.median(); mad = (lr - med).abs().median() * 1.4826
        if mad <= 0: continue
        z = (lr - med) / mad
        for ay in z[z.abs() > pol["seuil_z"]].index:
            fac = float(r[ay]); fmed = float(np.exp(med))
            lim = float(np.exp(med + np.sign(z[ay]) * pol["seuil_z"] * mad))
            ctx = ("facteur extrême (survenance %s, retard %s) : %.4f, score z = %.1f, borne robuste = %.4f"
                   % (ay, lag, fac, z[ay], lim))
            choix = questionner_actuaire("extremes", ctx, CHOIX["extremes"], pol["extremes"],
                                         _detail_extreme(t, obs, t.index.get_loc(ay), t.columns.get_loc(lag), fac, float(z[ay]),
                                                         med, mad, pol["seuil_z"], lim, fmed))
            apres, regle = {"conserver": (fac, "signalé"), "exclure": (np.nan, "exclu du calcul des facteurs"),
                            "winsoriser": (lim, "ramené à la borne robuste"),
                            "mediane": (fmed, "remplacé par la médiane")}[choix]
            if choix == "exclure": exclu.loc[ay, lag] = True
            f_corr.loc[ay, lag] = apres
            journal.append(dict(triangle=nom + " (facteur)", survenance=int(ay), retard=int(lag), avant=round(fac, 4),
                                apres=None if np.isnan(apres) else round(apres, 4), score_z=round(float(z[ay]), 1),
                                regle="EXTREME -> " + regle, choix_actuaire=choix))
    return f, f_corr, exclu

# --- orchestration
def preparer(df, politique=POLITIQUE, annee_eval=None):
    """df : colonnes canoniques (normaliser). Retourne le paquet pour les agents suivants."""
    valider_politique(politique); journal = []
    annee_eval = int(annee_eval or df.AccidentYear.max())
    dup = df.duplicated(["AccidentYear", "DevelopmentLag"]).sum()
    if dup: return dict(statut="BLOQUANT", raison="%d doublons (survenance, retard)" % dup, journal=journal)
    paye_brut = construire_triangle(df, "Paid", annee_eval); enc_brut = construire_triangle(df, "Incurred", annee_eval)
    obs = observe(paye_brut, annee_eval); paye, enc = paye_brut.copy(), enc_brut.copy()
    try:
        traiter_anomalies(paye, enc, obs, politique, journal)
        traiter_manquants(paye, "Paye", obs, politique, journal); traiter_manquants(enc, "Encouru", obs, politique, journal)
        f_brut, f_corr, exclu = traiter_extremes(paye, obs, politique, journal)
    except ValueError as e:
        return dict(statut="BLOQUANT", raison=str(e), journal=journal)
    pk = dict(Paye=paye, Encouru=enc, Paye_brut=paye_brut, Encouru_brut=enc_brut, Facteurs_bruts=f_brut,
              Facteurs_retenus=f_corr, Masque_exclusion=exclu)
    if "PremDIR" in df.columns: pk["Primes"] = df.groupby("AccidentYear")["PremDIR"].first()
    return dict(statut="ATTENTION" if journal else "OK", politique=politique, annee_evaluation=annee_eval,
                triangles=pk, journal=pd.DataFrame(journal))

MODE_INTERACTIF = False   # n8n ne peut pas répondre à input() : la POLITIQUE s'applique
