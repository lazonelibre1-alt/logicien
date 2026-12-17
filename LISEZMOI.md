# Le logicien (v1.1)

Bot Discord de vérification rhétorique pour La Zone Libre, dans une visée d'éducation populaire.
Il est distinct du magicien fougueux : autre application Discord, autre site Infomaniak, autre dépôt.

## Principes

- **Sur demande, et sur mots codes.** Le logicien répond à une commande contextuelle (clic droit sur un message, puis *Applications*), à une commande en texte ou à une interpellation (« Logicien, … »). Depuis la v1.1, il intervient aussi de lui-même quand un membre écrit un mot code (« homme de paille », « hors sujet », « réponds à la question »…) : voir plus bas.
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

## Interventions spontanées sur mots codes (v1.1)

Quand un membre écrit un mot code, il accuse un autre message d'un défaut d'argumentation. En pragma-dialectique, cette accusation est elle-même un point de vue, que son auteur doit pouvoir défendre (F. H. van Eemeren et R. Grootendorst, *A Systematic Theory of Argumentation*, Cambridge University Press, 2004, règle 2). Le logicien examine alors le message visé et pose les questions critiques du procédé invoqué.

- **Message visé** : celui auquel le membre répond (fonction *Répondre*). À défaut, si le message du membre est court (150 caractères au plus), le message précédent d'un autre membre, écrit moins de 5 minutes plus tôt. Jamais un message de bot, jamais un message de plus de 3 heures, jamais un message de moins de 25 caractères.
- **Analyse** : chaque mot code renvoie à une suite d'analyses (`declencheurs.json`). Par exemple, « homme de paille » donne la fiche du procédé, avec le propos d'origine et la réplique ; « réponds à la question » donne l'analyse de la réponse à côté ; « tu généralises » donne l'analyse tendance ou contre-exemple. « Sophisme » essaie le catalogue, l'analogie et la tendance. S'il ne trouve rien, il demande lequel.
- **Silence** : rien n'est publié si l'analyse ne relève rien, si le mot code est nié (« ce n'est pas un homme de paille »), s'il fait partie d'une question sur le terme (« c'est quoi un sophisme ? ») ou d'un aveu (« désolé pour l'argument d'autorité »), et dans les salons exclus (règlement, sanctions, humour, vie du serveur…).
- **Limites** : au plus une intervention spontanée par salon toutes les 10 minutes, une par membre déclencheur toutes les 5 minutes, 6 par heure et 30 par jour sur tout le serveur, et jamais deux fois sur le même message.
- **Pause** : un modérateur peut taper `!logicien pause [heures]` (24 h par défaut, `toujours` sans limite) dans un salon ou un fil, puis `!logicien reprise`. La pause d'un salon vaut aussi pour ses fils. Les commandes et les interpellations restent toujours possibles.
- **Interpellation** : « Logicien, … » au début d'un message, ou une mention du bot, en réponse au message à examiner. Le logicien répond toujours, même s'il ne relève rien, sans délai de salon, avec le délai de 15 s par membre.
- `!logicien mots` donne la liste des mots codes et les limites ; `python bot.py --essai mot "texte"` teste un texte hors ligne.
- **Calibrage** sur l'archive de deux ans (175 000 messages) : 790 messages contiennent un mot code. Avec ces règles, la simulation donne 262 interventions en deux ans, soit environ 0,36 par jour. Le maximum est de 8 un même jour.

## Boucle d'amélioration

1. Chaque analyse est écrite dans `journaux/interventions.csv`, avec la commande, le code du résultat et des extraits des messages. Les interventions spontanées y figurent avec la voie `spontane:<mot code>`, les interpellations avec la voie `appel:<mot code>`. Les silences sont notés dans `journaux/logicien.log`, avec leur motif.
2. Les membres réagissent sous l'analyse : 👍 si elle est juste, 👎 si elle est à côté, 🤔 si elle est discutable. Ils peuvent aussi répondre à l'analyse par `!erreur <commentaire>`. Ces retours vont dans `journaux/retours.csv`.
3. Les réactions sont aussi lisibles par l'API Discord. Chaque 👎 devient un cas dans `tests/corpus/*.jsonl`, avec l'attendu correct. On corrige ensuite les motifs jusqu'à ce que tout le corpus repasse.
4. Avant chaque livraison, deux contrôles doivent être conformes :
   - `python tests/corpus.py .` (non-régression du moteur) ;
   - `python tests/banc.py .`, qui fait tourner le bot avec les vrais objets discord.py 2.6.4 et ne simule que la couche HTTP.

## Fichiers

- `bot.py` : le client Discord (commandes, journal, réactions).
- `analyse.py` : le moteur, sans dépendance.
- `procedes.json` : le catalogue des procédés.
- `declencheurs.py` et `declencheurs.json` : les mots codes (repérage, négations, exclusions, limites, salons exclus).
- `lanceur.js` et `installer.sh` : l'hébergement Infomaniak, dans un sous-dossier du site du mage (voir `INFOMANIAK.txt`).
- `tests/` : le banc d'essai et le corpus.
- Dépendances exactes : `discord.py==2.6.4` et `python-dotenv==1.0.1`, avec Python 3.9 ou plus récent. Tests faits sous Python 3.11 et 3.13.

Essai sans Discord : `python bot.py --essai tendance "30 % des gens…" "je connais quelqu'un qui…"`.
