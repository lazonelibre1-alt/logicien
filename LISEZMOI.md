# Le logicien (v1.0)

Bot Discord de vérification rhétorique pour La Zone Libre, dans une visée d'éducation populaire.
Il est distinct du magicien fougueux : autre application Discord, autre site Infomaniak, autre dépôt.

## Principes

- **Sur demande seulement.** Le logicien n'intervient jamais de lui-même. Il répond à une commande contextuelle (clic droit sur un message, puis *Applications*) ou à une commande en texte.
- **Des indices et des questions, pas de verdict.** Le cadre est celui de la pragma-dialectique et de la théorie des schémas argumentatifs (D. Walton, C. Reed, F. Macagno, *Argumentation Schemes*, Cambridge University Press, 2008). Un même schéma est tantôt légitime, tantôt fallacieux selon le dialogue (C. L. Hamblin, *Fallacies*, 1970). Le bot relève donc les marqueurs du texte, puis pose la question critique correspondante.
- **Aucun modèle de langage, aucun coût par analyse.** Tout repose sur des règles et des motifs lexicaux en français (`analyse.py`), plus un catalogue éditable (`procedes.json`).
- **Méthode.** Les motifs ont été calibrés sur l'archive de deux ans du serveur : 170 000 messages et 67 000 paires réponse-message. Les motifs qui se déclenchaient sur des formules courantes ont été resserrés : « moi je… », « et toi ? », « pourquoi pas », « c'est quoi ». Le corpus de non-régression (`tests/corpus`) contient ces faux positifs, pour qu'ils ne reviennent pas.

## Les cinq analyses

| Commande contextuelle | En texte (en répondant au message) | Ce qu'elle fait |
|---|---|---|
| Réponse à côté | `!acote` | Confronte la réponse à la question. Elle compare l'acte demandé et l'acte accompli (norme, fait, cause, définition) et le niveau de généralité (tendance ou cas personnel). Elle repère aussi le déplacement vers la personne ou vers un autre cas, ainsi que les termes communs. Elle finit par la question en discussion : la réponse dit-elle oui, non, ou autre chose ? (C. Roberts, *Semantics & Pragmatics* 5, 2012). |
| Contre-exemple ou tendance | `!tendance` | Détermine si l'énoncé est statistique, générique ou universel. Si 30 % des gens ont X, 70 % ne l'ont pas, et un cas contraire ne réfute qu'un énoncé universel (∀). Face à « tous », elle reconnaît que le contre-exemple est recevable. |
| Rappeler le sujet | `!sujet` | Rappelle la question de départ : le titre et le premier message du fil, ou le sujet fixé par `!sujet <question>`. Elle donne la part des derniers messages qui en reprennent les termes et les termes nouveaux dominants. |
| Analogie ou dichotomie | `!analogie` | Repère « c'est comme », « autant dire », « soit… soit », « si t'es pas… t'es… ». Elle pose les questions critiques de l'analogie (ressemblance pertinente, différence décisive) et de l'alternative (exhaustivité, exclusivité, degré). |
| Procédé rhétorique | `!procede [nom]` | Cherche les 16 procédés du catalogue : autorité, popularité, ad hominem, tu quoque, détournement, homme de paille, pente glissante, nature, tradition, ignorance, post hoc, généralisation hâtive, question piège, pétition de principe, procès d'intention, appel aux conséquences. |

Autres commandes :
- `!logicien` affiche l'aide et `!procedes` la liste des procédés.
- `!sujet <question>` fixe le sujet : pour 12 h dans un salon, sans limite dans un fil. Dans un fil, seuls l'auteur du fil et les modérateurs peuvent le fixer.
- `!sujet effacer` retire le sujet fixé.

Limites :
- un même membre doit attendre 15 s entre deux analyses ;
- le serveur entier est plafonné à 60 analyses par heure ;
- aucune mention n'est jamais notifiée.

## Boucle d'amélioration

1. Chaque analyse est écrite dans `journaux/interventions.csv`, avec la commande, le code du résultat et des extraits des messages.
2. Les membres réagissent sous l'analyse : 👍 si elle est juste, 👎 si elle est à côté, 🤔 si elle est discutable. Ils peuvent aussi répondre à l'analyse par `!erreur <commentaire>`. Ces retours vont dans `journaux/retours.csv`.
3. Les réactions sont aussi lisibles par l'API Discord. Chaque 👎 devient un cas dans `tests/corpus/*.jsonl`, avec l'attendu correct. On corrige ensuite les motifs jusqu'à ce que tout le corpus repasse.
4. Avant chaque livraison, deux contrôles doivent être conformes :
   - `python tests/corpus.py .` (non-régression du moteur) ;
   - `python tests/banc.py .`, qui fait tourner le bot avec les vrais objets discord.py 2.6.4 et ne simule que la couche HTTP.

## Fichiers

- `bot.py` : le client Discord (commandes, journal, réactions).
- `analyse.py` : le moteur, sans dépendance.
- `procedes.json` : le catalogue des procédés.
- `lanceur.js` et `installer.sh` : l'hébergement Infomaniak, dans un sous-dossier du site du mage (voir `INFOMANIAK.txt`).
- `tests/` : le banc d'essai et le corpus.
- Dépendances exactes : `discord.py==2.6.4` et `python-dotenv==1.0.1`, avec Python 3.9 ou plus récent. Tests faits sous Python 3.11 et 3.13.

Essai sans Discord : `python bot.py --essai tendance "30 % des gens…" "je connais quelqu'un qui…"`.
