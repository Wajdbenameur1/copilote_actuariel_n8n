"""Extrait le code des notebooks fournis vers des modules importables (sans input(), sans upload Colab).
Usage : python build_modules.py <dossier_des_notebooks>"""
import json, sys, os
src = sys.argv[1] if len(sys.argv) > 1 else "."
def cells(nb, idx):
    return ["".join(nb["cells"][i]["source"]) for i in idx]

# ---------- QUALITÉ ----------
nb = json.load(open(os.path.join(src, "agent_qualite_v6__3_.ipynb")))
c = cells(nb, [5, 7, 10, 13, 14, 18, 21, 24])
c[0] = c[0].split("brut = charger_fichier(FICHIER)")[0]            # on ne charge pas de fichier à l'import
c[0] = c[0].replace("from IPython.display import display",
                    "try:\n    from IPython.display import display\nexcept Exception:\n    display = print")
out = "# AUTO-GÉNÉRÉ depuis agent_qualite_v6.ipynb (build_modules.py) - ne pas éditer à la main\n"
out += "\n\n".join(c) + "\n\nMODE_INTERACTIF = False   # n8n ne peut pas répondre à input() : la POLITIQUE s'applique\n"
open("core/qualite_core.py", "w", encoding="utf-8").write(out)

# ---------- STRESS ----------
nb = json.load(open(os.path.join(src, "Agent6_Scenarios_Stress-chat.ipynb")))
c = cells(nb, [2, 4, 6, 8, 10, 12, 14, 16])
c[0] = "import matplotlib\nmatplotlib.use('Agg')\n" + c[0]
c[1] = c[1].replace('os.makedirs(CONFIG["OUT_DIR"], exist_ok=True)', "")
c[2] = c[2].split("CSV_PATH = find_csv()")[0]                      # pas de chargement CSV : le triangle vient de l'agent Qualité
c[7] = c[7].replace("ENGINE = StressEngine(PF, CONFIG)", "ENGINE = None   # construit à la volée à partir du triangle nettoyé")
c[3] = c[3].split("# Mini-vérification")[0]                          # test de démo
c[6] = c[6].split('if CONFIG["USE_LLM"]:')[0]                       # évaluation des prompts (démo)
c[1] = c[1].replace('"USE_LLM": True', '"USE_LLM": False')           # routage par règles par défaut (pas de GPU/transformers)
out = "# AUTO-GÉNÉRÉ depuis Agent6_Scenarios_Stress-chat.ipynb (build_modules.py) - ne pas éditer à la main\n"
out += "\n\n".join(c) + "\n"
open("core/stress_core.py", "w", encoding="utf-8").write(out)
open("core/__init__.py", "w").write("")
print("OK : core/qualite_core.py, core/stress_core.py")
