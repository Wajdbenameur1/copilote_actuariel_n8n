"""Règles actuarielles de l'agent Provisionnement (seuils modifiables)."""
SEUILS = {
    "min_annees_historique": 5,        # en dessous : l'agent refuse de calculer
    "seuil_paye_chain_ladder": 0.90,   # >= 90 % déjà payé -> Chain-Ladder ; sinon Bornhuetter-Ferguson
    "cv_mack_alerte": 0.15,            # coefficient de variation Mack au-dessus duquel on alerte
    "erreur_backtest_alerte": 0.10,    # erreur relative moyenne du backtest au-dessus de laquelle on alerte
    "changement_cadence_alerte": 0.10, # écart de cadence de la dernière diagonale vs historique
    "ecart_bf_cl_alerte": 0.25,        # écart BF vs Chain-Ladder à signaler pour une année
    "sp_attendu_defaut": 0.75,         # utilisé seulement si aucune année mature ne permet de l'estimer
}
