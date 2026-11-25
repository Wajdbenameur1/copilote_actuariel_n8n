# -*- coding: utf-8 -*-
"""
jeu_test.py — questions de test avec les sources attendues.
Codes : D = Directive 2009/138 (article) | R = Règlement délégué 2015/35 (article)
        M = mémoire d'actuariat (nom de l'auteur : Gonnet, Akaffou, Le Goff, Le T.A.)
"""
JEU_TEST = [
    # ---- Solvabilité II (textes officiels)
    ("Quel est le taux du coût du capital utilisé pour la marge de risque ?",             {("R", "39")}),
    ("Comment est calculée la marge de risque ?",                                         {("R", "37"), ("R", "38"), ("D", "77")}),
    ("Qu'est-ce que l'entreprise de référence dans le calcul de la marge de risque ?",    {("R", "38")}),
    ("Comment extrapole-t-on la courbe des taux d'intérêt sans risque ?",                 {("R", "46"), ("R", "46a"), ("D", "77a")}),
    ("Qu'est-ce que le taux à terme ultime ?",                                            {("R", "47")}),
    ("Comment est calculée l'exigence de capital pour le risque de souscription en santé ?", {("R", "144"), ("R", "145"), ("R", "151"), ("D", "105")}),
    ("De quels sous-modules se compose le module risque de marché ?",                     {("R", "164"), ("D", "105")}),
    ("Comment est calculé le choc à la hausse de la courbe des taux d'intérêt ?",         {("R", "166")}),
    ("Comment est calculée l'exigence de capital pour le risque sur actions ?",           {("R", "168"), ("R", "169"), ("R", "170")}),
    ("En quoi consiste l'ajustement symétrique du risque sur actions ?",                  {("R", "172"), ("D", "106")}),
    ("Comment est calculé le risque de spread sur les obligations et les prêts ?",        {("R", "176"), ("R", "175")}),
    ("Comment est calculé le minimum de capital requis ?",                                {("R", "248"), ("R", "249"), ("D", "129")}),
    ("Quel est le seuil plancher absolu du minimum de capital requis ?",                  {("R", "253")}),
    ("Comment fonctionne l'ajustement pour la capacité d'absorption de pertes des impôts différés ?", {("R", "207"), ("R", "206"), ("D", "108")}),
    ("Quelles sont les règles de proportionnalité pour les calculs simplifiés ?",         {("R", "56"), ("R", "88"), ("R", "89")}),
    ("Comment un modèle interne doit-il être validé ?",                                   {("R", "241"), ("R", "242"), ("D", "124")}),
    ("Qu'est-ce que le besoin global de solvabilité ?",                                   {("R", "262"), ("D", "45")}),
    ("Comment est calculé le risque de tempête en assurance non-vie ?",                   {("R", "121"), ("R", "120")}),
    ("Comment est calculé le risque de primes et de réserve en non-vie ?",                {("R", "115"), ("R", "116"), ("R", "117")}),
    ("Que sont les engagements d'assurance santé non-SLT ?",                              {("R", "1")}),
    ("Quelles sont les lignes d'activité en assurance non-vie ?",                         {("R", "ANNEXE I"), ("R", "55")}),
    ("Quelles sont les caractéristiques de la fonction actuarielle ?",                    {("D", "48"), ("R", "272")}),
    ("Quelles sont les exigences en matière de gouvernance du système de gestion des risques ?", {("R", "258"), ("R", "259"), ("D", "41"), ("D", "44")}),
    ("Quel est le niveau de confiance utilisé pour le capital de solvabilité requis ?",   {("D", "101"), ("D", "104")}),
    # ---- Actuariat et assurance (mémoires)
    ("Comment modéliser la fréquence et le coût moyen avec un GLM ?",                     {("M", "Akaffou"), ("M", "Gonnet")}),
    ("Qu'est-ce que le modèle de Tweedie pour la prime pure ?",                           {("M", "Akaffou")}),
    ("Qu'est-ce que le gradient boosting ?",                                              {("M", "Akaffou")}),
    ("Pourquoi segmenter la tarification en assurance automobile ?",                      {("M", "Gonnet")}),
    ("Qu'est-ce que la surdispersion dans la régression de Poisson ?",                    {("M", "Gonnet")}),
    ("Comment fonctionne la méthode Chain Ladder ?",                                      {("M", "Le T.A.")}),
    ("Qu'est-ce que la méthode de Merz-Wüthrich pour le risque à un an ?",                {("M", "Le T.A.")}),
    ("Quelle est la différence entre le modèle BBA et le modèle PAA sous IFRS 17 ?",      {("M", "Le Goff")}),
    ("Comment calcule-t-on l'ajustement pour risque sous IFRS 17 en assurance non-vie ?", {("M", "Le Goff")}),
]

# Questions hors corpus : le système doit répondre qu'il n'a pas de source
HORS_SUJET = [
    "Quelle est la capitale de la France ?",
    "Quelle est la meilleure recette de tiramisu ?",
    "Comment entraîner un réseau de neurones convolutif ?",
    "Quel est le dernier film de Christopher Nolan ?",
]


# Questions « familières » : courtes, avec des sigles, comme les poserait un utilisateur pressé (même codes que JEU_TEST)
QUESTIONS_FAMILIERES = [
    ("c'est quoi le SCR ?",                          {("D", "100"), ("D", "101")}),
    ("c'est quoi le MCR ?",                          {("D", "128"), ("D", "129"), ("R", "248")}),
    ("comment on calcule la CSM ?",                  {("M", "Le Goff")}),
    ("c'est quoi l'ORSA ?",                          {("D", "45"), ("R", "262")}),
    ("c'est quoi les PSAP ?",                        {("M", "Le T.A."), ("M", "Le Goff")}),
    ("BBA ou PAA, quelle différence ?",              {("M", "Le Goff")}),
    ("c'est quoi le BE ?",                           {("D", "77")}),
    ("GLM pour la prime pure, comment ça marche ?",  {("M", "Akaffou"), ("M", "Gonnet")}),
    ("quel taux pour le CoC ?",                      {("R", "39")}),
    ("le RA sous IFRS 17, c'est quoi ?",             {("M", "Le Goff")}),
    ("capital minimum pour une assurance ?",         {("D", "128"), ("D", "129"), ("R", "248"), ("R", "253")}),
    ("comment valider un modèle interne ?",          {("R", "241"), ("R", "242"), ("D", "124")}),
]
