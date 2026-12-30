"""Le logicien : bot Discord de vérification rhétorique pour La Zone Libre (éducation populaire).

Principes (validés le 8 décembre 2026, complétés le 17 décembre 2026) :
- il intervient sur demande (commande contextuelle, « !commande », interpellation « Logicien, … ») et, de lui-même,
  quand un membre écrit un mot code (« homme de paille », « hors sujet »…, voir declencheurs.json), dans des
  limites strictes (délai par salon, plafonds horaires et quotidiens, silence s'il ne relève rien, pause par salon) ;
- il relève des indices par règles et motifs (analyse.py) et pose des questions critiques ;
  il ne rend pas de verdict sur les sophismes informels et n'utilise aucun modèle de langage ;
- chaque intervention est journalisée ; les réactions 👍 👎 🤔 et « !erreur » nourrissent le corpus
  d'échecs qui sert de tests de non-régression (tests/corpus).

Lancement : python bot.py   (jeton dans .env : DISCORD_TOKEN=...)
Essai hors ligne : python bot.py --essai acote "question" "réponse"   (voir --aide)
"""
from __future__ import annotations

import collections
import csv
import json
import logging
import logging.handlers
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import discord
from discord import app_commands

import analyse as A
import declencheurs as DCL

VERSION = "1.2"
DOSSIER = Path(__file__).resolve().parent
DOSSIER_JOURNAUX = DOSSIER / "journaux"
FICHIER_ETAT = DOSSIER / "etat.json"

GUILDE_PAR_DEFAUT = 771360301815693352      # La Zone Libre
DELAI_MEMBRE = 15                            # secondes entre deux demandes d'un même membre
PLAFOND_HEURE = 60                           # analyses par heure, tout le serveur
DUREE_SUJET_SALON = 12 * 3600                # un sujet fixé par !sujet dans un salon expire après 12 h
HISTORIQUE_SUJET = 40                        # messages relus pour mesurer la dérive
RECHERCHE_AMONT = 25                         # messages relus pour retrouver la question ou l'énoncé
EMOJIS_RETOUR = {"👍": "juste", "👎": "a_cote", "🤔": "discutable"}
AUCUNE_MENTION = discord.AllowedMentions.none()
# !logicien dire : membres autorisés en plus des modérateurs (ids séparés par des virgules ; défaut : David LZL)
AUTEURS_DIRE = {int(x) for x in re.findall(r"\d{15,}", os.environ.get("LOGICIEN_DIRE", "270153313704476673"))}

log = logging.getLogger("logicien")

AIDE = (
    "**Le logicien** : un outil d'éducation populaire à l'argumentation. Il parle lentement et commence toujours par "
    "transcrire le problème en symboles. Il relève des indices et pose des questions ; il ne juge pas les personnes et peut se tromper.\n"
    "**De lui-même**, quand un membre écrit un mot code en réponse à un message (« homme de paille », « hors sujet », "
    "« réponds à la question »…) : il examine le message visé. `!logicien mots` donne la liste et les limites. "
    "On peut aussi l'interpeller : « Logicien, … » en réponse à un message.\n"
    "**Clic droit sur un message** (appui long sur mobile) › *Applications* :\n"
    "• *Réponse à côté* : sur la réponse ; le logicien la confronte à la question.\n"
    "• *Contre-exemple ou tendance* : sur l'objection ; il distingue proportion, généralité et « tous ».\n"
    "• *Rappeler le sujet* : rappelle la question de départ du fil et mesure la dérive.\n"
    "• *Analogie ou dichotomie* : pose les questions critiques de la comparaison ou de l'alternative.\n"
    "• *Procédé rhétorique* : cherche les procédés du catalogue (autorité, homme de paille, pente glissante…).\n"
    "**En texte**, en répondant au message visé : `!acote`, `!tendance`, `!sujet`, `!analogie`, `!procede [nom]`. "
    "`!procedes` donne la liste ; `!sujet <question>` fixe le sujet du salon (12 h) ou du fil.\n"
    "**Modérateurs** : `!logicien pause [heures]` le fait taire de lui-même dans le salon (24 h par défaut, `toujours` sans limite), "
    "`!logicien reprise` le rétablit.\n"
    "**Votre avis** : 👍 juste · 👎 à côté · 🤔 discutable sous chaque analyse, ou `!erreur <commentaire>` en réponse à l'analyse. "
    "Ces retours servent à corriger le logicien.\n"
    "-# *Die Welt ist vernünftig.* (« Le monde est rationnel. » K. Gödel, d'après H. Wang, *A Logical Journey*, 1996, p. 316)"
)

COMMANDES_TEXTE = {
    "acote": "acote", "a-cote": "acote", "hors-sujet": "acote", "horssujet": "acote",
    "tendance": "tendance", "contre-exemple": "tendance", "contreexemple": "tendance",
    "sujet": "sujet",
    "analogie": "analogie", "dichotomie": "analogie",
    "procede": "procede", "procedes": "procedes",
    "logicien": "aide",
    "erreur": "erreur",
}


# ---------------------------------------------------------------------------------------------
# Journal, état, limites
# ---------------------------------------------------------------------------------------------

def maintenant() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Journal:
    COLONNES = {
        "interventions.csv": ["horodatage", "commande", "voie", "salon", "demandeur", "id_reponse_bot", "id_cible",
                              "id_source", "code", "texte_source", "texte_cible"],
        "retours.csv": ["horodatage", "id_reponse_bot", "emoji", "sens", "membre", "commentaire"],
    }

    def __init__(self, dossier: Path):
        self.dossier = dossier

    def ecrire(self, fichier: str, valeurs: dict) -> None:
        try:
            self.dossier.mkdir(exist_ok=True)
            chemin = self.dossier / fichier
            neuf = not chemin.exists()
            with chemin.open("a", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=self.COLONNES[fichier])
                if neuf:
                    w.writeheader()
                w.writerow({k: valeurs.get(k, "") for k in self.COLONNES[fichier]})
        except OSError as exc:  # un disque plein ne doit pas arrêter le bot
            log.error("journal %s non écrit : %s", fichier, exc)


class Etat:
    """Sujets fixés par !sujet et pauses des interventions spontanées, conservés entre deux redémarrages (etat.json)."""

    def __init__(self, chemin: Path):
        self.chemin = chemin
        self.sujets: dict[str, dict] = {}
        self.pauses: dict[str, float] = {}       # salon -> fin de la pause (horodatage Unix), 0 : sans limite
        try:
            donnees = json.loads(chemin.read_text(encoding="utf-8"))
            self.sujets = donnees.get("sujets", {})
            self.pauses = {str(k): float(v) for k, v in donnees.get("pauses", {}).items()}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError, TypeError) as exc:
            log.warning("etat.json illisible (%s) : on repart de zéro", exc)

    def sauver(self) -> None:
        tmp = self.chemin.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps({"sujets": self.sujets, "pauses": self.pauses}, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self.chemin)
        except OSError as exc:
            log.error("etat.json non écrit : %s", exc)

    def sujet(self, salon_id: int, fil: bool) -> dict | None:
        s = self.sujets.get(str(salon_id))
        if s and not fil and time.time() - s.get("ts", 0) > DUREE_SUJET_SALON:
            return None
        return s

    def fixer(self, salon_id: int, texte: str | None, auteur: str) -> None:
        if texte is None:
            self.sujets.pop(str(salon_id), None)
        else:
            self.sujets[str(salon_id)] = {"texte": texte, "auteur": auteur, "ts": time.time()}
        self.sauver()

    def en_pause(self, *salons: int | None) -> bool:
        """Vrai si l'un des salons (le salon, ou le salon parent d'un fil) est en pause."""
        for salon_id in salons:
            if salon_id is None:
                continue
            fin = self.pauses.get(str(salon_id))
            if fin is not None and (fin == 0 or fin > time.time()):
                return True
        return False

    def pause(self, salon_id: int, heures: float | None) -> None:
        """heures None : sans limite ; 0 ou moins : reprise."""
        if heures is not None and heures <= 0:
            self.pauses.pop(str(salon_id), None)
        else:
            self.pauses[str(salon_id)] = 0 if heures is None else time.time() + heures * 3600
        self.sauver()


class Limiteur:
    def __init__(self, delai: float = DELAI_MEMBRE, plafond: int = PLAFOND_HEURE):
        self.delai, self.plafond = delai, plafond
        self.dernier: dict[int, float] = {}
        self.heure: collections.deque = collections.deque()

    def refus(self, membre_id: int) -> str | None:
        t = time.monotonic()
        while self.heure and t - self.heure[0] > 3600:
            self.heure.popleft()
        if len(self.heure) >= self.plafond:
            return "Le logicien a atteint son plafond horaire d'analyses ; réessayez plus tard."
        reste = self.delai - (t - self.dernier.get(membre_id, -1e9))
        if reste > 0:
            return f"Patientez encore {int(reste) + 1} s avant une nouvelle analyse."
        self.dernier[membre_id] = t
        self.heure.append(t)
        return None


class Garde:
    """Limites des interventions spontanées (mots codes) : délai par salon, délai par membre déclencheur,
    plafonds par heure et par jour sur tout le serveur, un seul examen par message visé.
    La place est réservée avant toute lecture sur Discord (deux mots codes simultanés ne donnent qu'une
    intervention) et rendue si l'analyse ne relève rien."""

    def __init__(self, limites: dict):
        self.limites = limites
        self.salons: dict[int, float] = {}
        self.membres: dict[int, float] = {}
        self.cibles: dict[int, float] = {}
        self.publications: collections.deque = collections.deque()

    def _purger(self, t: float) -> None:
        while self.publications and t - self.publications[0] > 86400:
            self.publications.popleft()
        if len(self.cibles) > 5000:
            self.cibles = {k: v for k, v in self.cibles.items() if t - v < 86400}

    def reserver(self, salon_id: int, membre_id: int) -> tuple | str:
        """Jeton de réservation, ou motif du refus (texte)."""
        t, L = time.monotonic(), self.limites
        self._purger(t)
        if sum(1 for x in self.publications if t - x <= 3600) >= L["par_heure"]:
            return "plafond horaire atteint"
        if len(self.publications) >= L["par_jour"]:
            return "plafond quotidien atteint"
        reste = L["delai_salon_secondes"] - (t - self.salons.get(salon_id, -1e9))
        if reste > 0:
            return f"délai du salon ({int(reste) + 1} s restantes)"
        reste = L["delai_membre_secondes"] - (t - self.membres.get(membre_id, -1e9))
        if reste > 0:
            return f"délai du membre déclencheur ({int(reste) + 1} s restantes)"
        jeton = (salon_id, self.salons.get(salon_id), membre_id, self.membres.get(membre_id), t)
        self.salons[salon_id] = self.membres[membre_id] = t
        self.publications.append(t)
        return jeton

    def deja_vue(self, cible_id: int) -> bool:
        return cible_id in self.cibles

    def marquer(self, cible_id: int) -> None:
        self.cibles[cible_id] = time.monotonic()

    def annuler(self, jeton: tuple) -> None:
        """Rend la place réservée (rien n'a été publié)."""
        salon_id, avant_salon, membre_id, avant_membre, t = jeton
        for registre, cle, avant in ((self.salons, salon_id, avant_salon), (self.membres, membre_id, avant_membre)):
            if registre.get(cle) == t:
                if avant is None:
                    registre.pop(cle, None)
                else:
                    registre[cle] = avant
        try:
            self.publications.remove(t)
        except ValueError:
            pass


# ---------------------------------------------------------------------------------------------
# Lecture des messages autour de la cible
# ---------------------------------------------------------------------------------------------

def nom(m: discord.Message | None) -> str:
    if m is None:
        return "?"
    return getattr(m.author, "display_name", None) or m.author.name


async def message_reference(msg: discord.Message) -> discord.Message | None:
    ref = msg.reference
    if ref is None or ref.message_id is None:
        return None
    if isinstance(ref.resolved, discord.Message):
        return ref.resolved
    if ref.channel_id != msg.channel.id:
        return None
    try:
        return await msg.channel.fetch_message(ref.message_id)
    except (discord.NotFound, discord.Forbidden, discord.HTTPException):
        return None


async def precedent(msg: discord.Message, critere, limite: int = RECHERCHE_AMONT) -> discord.Message | None:
    """Message antérieur le plus proche, d'un autre auteur humain, qui satisfait le critère."""
    try:
        async for m in msg.channel.history(limit=limite, before=msg):
            if m.author.bot or m.author.id == msg.author.id or not m.content:
                continue
            if critere(m):
                return m
    except (discord.Forbidden, discord.HTTPException) as exc:
        log.warning("historique illisible dans #%s : %s", getattr(msg.channel, "name", "?"), exc)
    return None


async def sujet_du_salon(etat: Etat, salon) -> tuple[str, str] | None:
    """(texte du sujet, origine) : sujet fixé par !sujet, sinon titre et premier message du fil."""
    fil = isinstance(salon, discord.Thread)
    s = etat.sujet(salon.id, fil)
    if s:
        return s["texte"], f"fixé par {s['auteur']}"
    if not fil:
        return None
    premier = None
    for lieu in (salon, salon.parent):  # forum : dans le fil ; fil de salon textuel : dans le salon parent
        if lieu is None or not hasattr(lieu, "fetch_message"):
            continue
        try:
            premier = await lieu.fetch_message(salon.id)
            break
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            continue
    texte = salon.name + (f" : {premier.content}" if premier and premier.content else "")
    return texte, "titre et premier message du fil" if premier else "titre du fil"


async def recents(salon) -> list[str]:
    textes = []
    try:
        async for m in salon.history(limit=HISTORIQUE_SUJET):
            if not m.author.bot and m.content and not m.content.startswith("!"):
                textes.append(m.content)
    except (discord.Forbidden, discord.HTTPException) as exc:
        log.warning("historique illisible : %s", exc)
    return textes


def peut_fixer_sujet(membre, salon) -> bool:
    if not isinstance(salon, discord.Thread):
        return True
    if salon.owner_id == membre.id:
        return True
    perms = salon.permissions_for(membre) if isinstance(membre, discord.Member) else None
    return bool(perms and (perms.manage_messages or perms.manage_threads))


# ---------------------------------------------------------------------------------------------
# Analyses : (texte, code, message source éventuel)
# ---------------------------------------------------------------------------------------------

class Logicien:
    def __init__(self, client: discord.Client):
        self.client = client
        self.catalogue = A.charger_catalogue()
        self.journal = Journal(DOSSIER_JOURNAUX)
        self.etat = Etat(FICHIER_ETAT)
        self.limiteur = Limiteur()
        try:
            self.config = DCL.charger()
            manquants = DCL.verifier_procedes(self.config, self.catalogue)
            if manquants:
                raise ValueError("procédés absents de procedes.json : " + ", ".join(manquants))
        except (OSError, ValueError, KeyError, re.error) as exc:  # les commandes restent disponibles
            log.error("declencheurs.json inutilisable (%s) : interventions spontanées désactivées", exc)
            self.config = None
        self.garde = Garde(self.config.limites if self.config else dict(DCL.LIMITES_PAR_DEFAUT))

    async def analyser(self, commande: str, cible: discord.Message, argument: str = "") -> tuple[str, str, discord.Message | None]:
        if commande == "acote":
            source = (await message_reference(cible)
                      or await precedent(cible, lambda m: A.est_question(m.content))
                      or await precedent(cible, lambda m: True, 10))
            if source is None:
                return ("Je ne retrouve pas le message auquel celui-ci répond. Utilisez la fonction *Répondre* de Discord, "
                        "puis demandez l'analyse sur la réponse.", "acote:source_introuvable", None)
            texte, code = A.analyser_a_cote(source.content, cible.content, nom(source), nom(cible))
            return texte, code, source
        if commande == "tendance":
            source = await message_reference(cible) or await precedent(
                cible, lambda m: A.nature_enonce(A.profiler(m.content), m.content) is not None)
            if source is None:
                if A.nature_enonce(A.profiler(cible.content), cible.content):  # demandée sur l'énoncé lui-même
                    texte, code = A.analyser_tendance(cible.content, None, nom(cible))
                    return texte, code, None
                return ("Je ne retrouve pas l'énoncé auquel cette objection répond (ni réponse Discord, ni proportion ou généralité "
                        "dans les messages précédents). Demandez l'analyse sur l'objection, envoyée avec la fonction *Répondre*.",
                        "tendance:source_introuvable", None)
            texte, code = A.analyser_tendance(source.content, cible.content, nom(source), nom(cible))
            return texte, code, source
        if commande == "sujet":
            trouve = await sujet_du_salon(self.etat, cible.channel)
            if trouve is None:
                return ("Aucun sujet n'est fixé dans ce salon. Fixez-le avec `!sujet <question>` (valable 12 h), "
                        "ou ouvrez un fil : son titre servira de question de départ.", "sujet:aucun", None)
            textes = await recents(cible.channel)  # les derniers messages du salon ou du fil
            comparer = not cible.content.startswith("!")  # « !sujet » tapé seul : pas de message à situer
            texte, code = A.analyser_sujet(trouve[0], textes, trouve[1], cible.content if comparer else None, nom(cible))
            return texte, code, None
        if commande == "analogie":
            texte, code = A.analyser_analogie(cible.content, nom(cible))
            return texte, code, None
        if commande == "procede":
            texte, code = A.analyser_procede(self.catalogue, cible.content, nom(cible), argument or None)
            return texte, code, None
        raise ValueError(commande)

    def noter(self, commande, voie, cible, source, code, reponse_id, demandeur_id) -> None:
        self.journal.ecrire("interventions.csv", {
            "horodatage": maintenant(), "commande": commande, "voie": voie,
            "salon": getattr(cible.channel, "id", ""), "demandeur": demandeur_id, "id_reponse_bot": reponse_id or "",
            "id_cible": cible.id, "id_source": source.id if source else "", "code": code,
            "texte_source": A.extrait(source.content, 400) if source else "", "texte_cible": A.extrait(cible.content, 400)})
        log.info("analyse %s (%s) sur %s : %s", commande, voie, cible.id, code)

    # ---- voie 1 : commandes contextuelles ------------------------------------------------------
    async def par_menu(self, interaction: discord.Interaction, cible: discord.Message, commande: str) -> None:
        if not cible.content:
            await interaction.response.send_message("Ce message ne contient pas de texte à analyser.", ephemeral=True)
            return
        refus = self.limiteur.refus(interaction.user.id)
        if refus:
            await interaction.response.send_message(refus, ephemeral=True)
            return
        await interaction.response.defer(thinking=True)
        try:
            texte, code, source = await self.analyser(commande, cible)
        except Exception:  # noqa: BLE001 : l'erreur est journalisée et signalée sans arrêter le bot
            log.exception("analyse %s en échec", commande)
            texte, code, source = "Analyse impossible : erreur interne, notée dans le journal.", f"{commande}:erreur", None
        rep = await interaction.edit_original_response(content=A.borner(texte), allowed_mentions=AUCUNE_MENTION)
        self.noter(commande, "menu", cible, source, code, rep.id, interaction.user.id)

    # ---- voie 2 : commandes en texte -----------------------------------------------------------
    async def par_texte(self, message: discord.Message) -> None:
        m = re.match(r"^!(\S+)\s*(.*)$", message.content.strip(), re.S)
        if not m:
            return
        commande = COMMANDES_TEXTE.get(A.normaliser(m.group(1)))
        if commande is None:
            return
        argument = m.group(2).strip()
        if commande == "aide":
            sous = A.normaliser(argument).split()
            if sous and sous[0] == "dire":
                await self.dire(message, re.sub(r"^\S+\s*", "", argument, count=1))
            elif sous and sous[0] in ("pause", "reprise", "reprendre"):
                await self.regler_pause(message, sous)
            elif sous and sous[0] in ("mots", "mots-codes", "declencheurs"):
                await self.repondre(message, DCL.liste_mots(self.config) if self.config else
                                    "Les interventions spontanées sont désactivées (fichier declencheurs.json illisible).")
            else:
                await self.repondre(message, AIDE)
            return
        if commande == "procedes":
            await self.repondre(message, A.liste_procedes(self.catalogue))
            return
        if commande == "erreur":
            await self.erreur(message, argument)
            return
        if commande == "sujet" and argument:
            await self.fixer_sujet(message, argument)
            return
        refus = self.limiteur.refus(message.author.id)
        if refus:
            log.info("demande de %s refusée : %s", message.author.id, refus)
            return
        cible = await message_reference(message)
        if cible is None and commande != "sujet":
            cible = await precedent(message, lambda x: True, 10)
        if commande == "sujet" and cible is None:
            cible = message
        if cible is None or not cible.content:
            await self.repondre(message, "Répondez (fonction *Répondre*) au message à analyser en tapant la commande.")
            return
        try:
            texte, code, source = await self.analyser(commande, cible, argument)
        except Exception:  # noqa: BLE001
            log.exception("analyse %s en échec", commande)
            texte, code, source = "Analyse impossible : erreur interne, notée dans le journal.", f"{commande}:erreur", None
        rep = await self.repondre(message, texte)
        self.noter(commande, "texte", cible, source, code, rep.id if rep else "", message.author.id)

    async def dire(self, message: discord.Message, texte: str) -> None:
        """!logicien dire <texte> : publie le texte tel quel (en réponse au message cité, s'il y en a un), puis efface la commande."""
        perms = message.channel.permissions_for(message.author) if isinstance(message.author, discord.Member) else None
        if message.author.id not in AUTEURS_DIRE and not (perms and perms.manage_messages):
            await self.repondre(message, "Seuls les modérateurs peuvent faire parler le logicien.")
            return
        texte = texte.strip()
        if not texte:
            await self.repondre(message, "Usage : `!logicien dire <texte>`, en réponse (fonction *Répondre*) au message visé ou seul.")
            return
        texte = A.borner(texte)
        cible = await message_reference(message)
        envoye = None
        try:
            if cible is not None:
                try:
                    envoye = await cible.reply(texte, mention_author=False, allowed_mentions=AUCUNE_MENTION)
                except discord.Forbidden:
                    raise
                except discord.HTTPException as exc:
                    log.info("dire : réponse citée refusée (%s), envoi simple", exc)
            if envoye is None:
                envoye = await message.channel.send(texte, allowed_mentions=AUCUNE_MENTION)
        except discord.HTTPException as exc:
            log.warning("dire : envoi impossible dans %s : %s", message.channel.id, exc)
            return
        log.info("dire : %s publié dans %s par %s", envoye.id, message.channel.id, message.author.id)
        try:
            await message.delete()
        except discord.HTTPException as exc:
            log.info("dire : commande non effacée (%s) : droit « Gérer les messages » absent ?", exc)

    async def regler_pause(self, message: discord.Message, sous: list[str]) -> None:
        """!logicien pause [heures|toujours] et !logicien reprise : modérateurs seulement, salon ou fil courant."""
        perms = message.channel.permissions_for(message.author) if isinstance(message.author, discord.Member) else None
        if not (perms and (perms.manage_messages or perms.manage_threads)):
            await self.repondre(message, "Seuls les modérateurs peuvent mettre le logicien en pause.")
            return
        if sous[0] != "pause":
            self.etat.pause(message.channel.id, 0)
            await self.repondre(message, "Le logicien reprend ses interventions spontanées dans ce salon.")
            log.info("reprise dans %s par %s", message.channel.id, message.author.id)
            return
        brut = sous[1].replace(",", ".") if len(sous) > 1 else "24"
        if brut in ("toujours", "illimite", "definitif", "definitivement"):
            heures = None
        else:
            try:
                heures = float(re.sub(r"h$", "", brut))
            except ValueError:
                await self.repondre(message, "Usage : `!logicien pause [heures]` (24 par défaut) ou `!logicien pause toujours`.")
                return
            if not 0 < heures <= 24 * 365:
                await self.repondre(message, "Durée hors limites : de quelques minutes à 8 760 heures, ou `toujours`.")
                return
        self.etat.pause(message.channel.id, heures)
        duree = "sans limite de durée" if heures is None else f"pour {A._fmt(heures)} h"
        await self.repondre(message, f"Le logicien n'interviendra plus de lui-même dans ce salon {duree}. "
                                     "Il répond toujours aux demandes (commandes, interpellations). `!logicien reprise` pour le rétablir.")
        log.info("pause dans %s par %s (%s)", message.channel.id, message.author.id, duree)

    # ---- voie 3 : interventions spontanées (mots codes) et interpellations ----------------------
    async def cible_spontanee(self, message: discord.Message, nominal: bool) -> discord.Message | None:
        """Message visé : celui auquel le membre répond ; à défaut, pour un message court, le précédent d'un autre membre."""
        L = self.config.limites
        cible = await message_reference(message)
        if cible is None:
            if not nominal and len(message.content) > L["sans_reponse_longueur_max_declencheur"]:
                return None
            cible = await precedent(message, lambda m: True, L["messages_remontes"])
            if cible is not None and not nominal and \
                    (message.created_at - cible.created_at).total_seconds() > L["sans_reponse_delai_max_secondes"]:
                return None
        if cible is None or cible.author.bot or not cible.content or cible.content.lstrip().startswith("!"):
            return None
        if not nominal:
            if cible.author.id == message.author.id or len(cible.content) < L["longueur_min_cible"]:
                return None
            if (message.created_at - cible.created_at).total_seconds() > L["anciennete_max_cible_minutes"] * 60:
                return None
        return cible

    async def analyser_detection(self, det: DCL.Detection, cible: discord.Message):
        """Essaie les analyses du mot code dans l'ordre ; rend (texte, code, source, analyse) ou None (se taire)."""
        premier = None
        for etape in det.analyses:
            sorte, _, nom_procede = etape.partition(":")
            if sorte == "procede":
                origine = await message_reference(cible) if nom_procede == "homme-de-paille" else None
                if origine is not None and (origine.author.bot or not origine.content):
                    origine = None
                texte, code = A.analyser_procede(self.catalogue, cible.content, nom(cible), nom_procede or None,
                                                 (nom(origine), origine.content) if origine else None)
                source = origine
            elif sorte == "tendance" and "anecdote" not in A.profiler(cible.content).indices \
                    and A.nature_enonce(A.profiler(cible.content), cible.content):
                texte, code = A.analyser_tendance(cible.content, None, nom(cible))  # le message visé est la généralité
                source = None
            else:
                texte, code, source = await self.analyser(sorte, cible)
            if premier is None:
                premier = (texte, code, source, sorte)
            if not DCL.est_vide(code, bool(source is not None and A.est_question(source.content))):
                return texte, code, source, sorte
        if det.si_rien == "preciser":
            texte, code = DCL.demande_de_precision(det, nom(cible), self.catalogue)
            return texte, code, None, "precision"
        if det.si_rien == "repondre":
            return premier
        return None

    async def spontane(self, message: discord.Message) -> None:
        cfg = self.config
        if cfg is None or self.client.user is None:
            return
        mention = re.search(rf"<@!?{self.client.user.id}>", message.content) is not None
        det = DCL.detecter(cfg, message.content, mention)
        if det is None:
            return
        salon = message.channel
        parent_id = getattr(salon, "parent_id", None)
        if not det.nominal:
            if not cfg.actif:
                return
            if salon.id in cfg.salons_exclus or parent_id in cfg.salons_exclus:
                log.info("mot code %s dans un salon exclu (%s) : silence", det.id, salon.id)
                return
            if self.etat.en_pause(salon.id, parent_id):
                log.info("mot code %s dans un salon en pause (%s) : silence", det.id, salon.id)
                return
            jeton = self.garde.reserver(salon.id, message.author.id)
            if isinstance(jeton, str):
                log.info("mot code %s dans %s : silence (%s)", det.id, salon.id, jeton)
                return
        else:
            refus = self.limiteur.refus(message.author.id)
            if refus:
                log.info("interpellation de %s refusée : %s", message.author.id, refus)
                return
            jeton = None
        publie = False
        try:
            cible = await self.cible_spontanee(message, det.nominal)
            if cible is None:
                log.info("mot code %s (message %s) : aucun message visé recevable, silence", det.id, message.id)
                if det.nominal:
                    resolu = message.reference.resolved if message.reference else None
                    if isinstance(resolu, discord.Message) and resolu.author.bot:
                        aide = ("Le logicien n'examine pas les messages des bots. Pour contester une de ses analyses : "
                                "👎 sous l'analyse, ou `!erreur <commentaire>` en réponse à celle-ci.")
                    else:
                        aide = "Répondez (fonction *Répondre*) au message à examiner en m'interpellant."
                    publie = await self.repondre(message, aide) is not None
                return
            if not det.nominal and self.garde.deja_vue(cible.id):
                log.info("mot code %s : message %s déjà examiné, silence", det.id, cible.id)
                return
            try:
                resultat = await self.analyser_detection(det, cible)
            except Exception:  # noqa: BLE001 : journalisé, sans arrêter le bot ni publier
                log.exception("intervention spontanée %s en échec", det.id)
                return
            if resultat is None:
                log.info("mot code %s sur %s : rien de relevé, silence", det.id, cible.id)
                return
            texte, code, source, sorte = resultat
            rep = await self.repondre(message, DCL.entete(det, nom(cible)) + "\n" + texte)
            publie = True  # même refusée par Discord (droits), la place reste prise : pas de nouvel essai en boucle
            self.garde.marquer(cible.id)
            self.noter(sorte, ("appel:" if det.nominal else "spontane:") + det.id, cible, source, code,
                       rep.id if rep else "", message.author.id)
        finally:
            if jeton is not None and not publie:
                self.garde.annuler(jeton)

    async def fixer_sujet(self, message: discord.Message, argument: str) -> None:
        if not peut_fixer_sujet(message.author, message.channel):
            await self.repondre(message, "Dans un fil, seul son auteur ou un modérateur peut changer le sujet. "
                                         "`!sujet` seul rappelle le sujet actuel.")
            return
        fil = isinstance(message.channel, discord.Thread)
        if A.normaliser(argument) in ("effacer", "aucun", "supprimer"):
            self.etat.fixer(message.channel.id, None, nom(message))
            await self.repondre(message, "Sujet effacé." + (" Le titre du fil sert de nouveau de question de départ." if fil else ""))
            return
        texte = argument[:500]
        self.etat.fixer(message.channel.id, texte, nom(message))
        duree = "" if fil else " pour 12 h"
        await self.repondre(message, f"Sujet fixé{duree} : « {A.extrait(texte, 300)} ». `!sujet` (ou *Rappeler le sujet*) le rappellera.")
        log.info("sujet fixé dans %s par %s", message.channel.id, message.author.id)

    async def erreur(self, message: discord.Message, commentaire: str) -> None:
        ref = await message_reference(message)
        if ref is None or ref.author.id != self.client.user.id:
            await self.repondre(message, "Utilisez `!erreur <commentaire>` en répondant (fonction *Répondre*) à l'analyse du logicien concernée.")
            return
        self.journal.ecrire("retours.csv", {"horodatage": maintenant(), "id_reponse_bot": ref.id, "emoji": "!erreur",
                                            "sens": "commentaire", "membre": message.author.id, "commentaire": commentaire[:1000]})
        await self.repondre(message, "Merci, c'est noté pour la prochaine révision du logicien.")

    async def repondre(self, message: discord.Message, texte: str) -> discord.Message | None:
        texte = A.borner(texte)
        try:
            return await message.reply(texte, mention_author=False, allowed_mentions=AUCUNE_MENTION)
        except discord.Forbidden as exc:
            log.warning("réponse interdite dans %s : %s", message.channel.id, exc)
            return None
        except discord.HTTPException as exc:  # message d'origine supprimé entre-temps, etc. : envoi simple
            log.info("réponse citée refusée (%s), envoi simple", exc)
            try:
                return await message.channel.send(texte, allowed_mentions=AUCUNE_MENTION)
            except discord.HTTPException as exc2:
                log.warning("envoi impossible dans %s : %s", message.channel.id, exc2)
                return None

    # ---- retours par réaction ------------------------------------------------------------------
    def retour_reaction(self, payload: discord.RawReactionActionEvent) -> None:
        if self.client.user is None or payload.message_author_id != self.client.user.id or payload.user_id == self.client.user.id:
            return
        sens = EMOJIS_RETOUR.get(str(payload.emoji))
        if sens is None:
            return
        self.journal.ecrire("retours.csv", {"horodatage": maintenant(), "id_reponse_bot": payload.message_id,
                                            "emoji": str(payload.emoji), "sens": sens, "membre": payload.user_id})
        log.info("retour %s sur %s", sens, payload.message_id)


# ---------------------------------------------------------------------------------------------
# Client Discord
# ---------------------------------------------------------------------------------------------

MENUS = [("Réponse à côté", "acote"), ("Contre-exemple ou tendance", "tendance"), ("Rappeler le sujet", "sujet"),
         ("Analogie ou dichotomie", "analogie"), ("Procédé rhétorique", "procede")]


def creer_client(guilde_id: int | None = GUILDE_PAR_DEFAUT) -> discord.Client:
    intents = discord.Intents.none()
    intents.guilds = True
    intents.guild_messages = True
    intents.message_content = True
    intents.guild_reactions = True
    client = discord.Client(intents=intents, allowed_mentions=AUCUNE_MENTION)
    arbre = app_commands.CommandTree(client)
    logicien = Logicien(client)
    client.logicien = logicien
    client.arbre = arbre
    guilde = discord.Object(id=guilde_id) if guilde_id else None

    def fabriquer(commande: str):
        async def rappel(interaction: discord.Interaction, message: discord.Message) -> None:
            await logicien.par_menu(interaction, message, commande)
        return rappel

    for libelle, commande in MENUS:
        arbre.add_command(app_commands.ContextMenu(name=libelle, callback=fabriquer(commande)), guild=guilde)

    @arbre.error
    async def erreur_arbre(interaction: discord.Interaction, exc: app_commands.AppCommandError) -> None:
        log.error("commande contextuelle en échec : %r", exc, exc_info=exc)

    async def setup_hook() -> None:
        try:
            synchro = await arbre.sync(guild=guilde)
            log.info("commandes contextuelles enregistrées : %s", ", ".join(c.name for c in synchro))
        except discord.HTTPException as exc:
            log.error("enregistrement des commandes contextuelles refusé (%s) : le bot a-t-il été invité avec "
                      "« applications.commands » ? Les commandes en texte fonctionnent quand même.", exc)
    client.setup_hook = setup_hook

    @client.event
    async def on_ready() -> None:
        log.info("Le logicien %s connecté en tant que %s (%d serveur(s))", VERSION, client.user, len(client.guilds))

    @client.event
    async def on_message(message: discord.Message) -> None:
        if message.author.bot or message.guild is None or not message.content:
            return
        try:
            if message.content.startswith("!"):
                await logicien.par_texte(message)
            else:
                await logicien.spontane(message)
        except Exception:  # noqa: BLE001
            log.exception("traitement de « %s » en échec", A.extrait(message.content, 60))

    @client.event
    async def on_raw_reaction_add(payload: discord.RawReactionActionEvent) -> None:
        logicien.retour_reaction(payload)

    return client


def configurer_journaux() -> None:
    niveau = os.environ.get("NIVEAU_JOURNAL", "INFO").upper()
    logging.basicConfig(level=getattr(logging, niveau, logging.INFO), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        DOSSIER_JOURNAUX.mkdir(exist_ok=True)
        h = logging.handlers.RotatingFileHandler(DOSSIER_JOURNAUX / "logicien.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        logging.getLogger().addHandler(h)
    except OSError as exc:
        log.warning("journal fichier indisponible : %s", exc)


def essai(args: list[str]) -> int:
    """Analyse hors ligne, sans Discord : python bot.py --essai <acote|tendance|analogie|procede|sujet|mot> texte [texte2]"""
    if not args:
        print(essai.__doc__)
        return 2
    quoi, textes = args[0], args[1:]
    if quoi == "acote" and len(textes) == 2:
        print(A.analyser_a_cote(textes[0], textes[1], "A", "B")[0])
    elif quoi == "tendance" and len(textes) == 2:
        print(A.analyser_tendance(textes[0], textes[1], "A", "B")[0])
    elif quoi == "analogie" and len(textes) == 1:
        print(A.analyser_analogie(textes[0], "A")[0])
    elif quoi == "procede" and len(textes) in (1, 2):
        print(A.analyser_procede(A.charger_catalogue(), textes[0], "A", textes[1] if len(textes) == 2 else None)[0])
    elif quoi == "sujet" and len(textes) >= 2:
        print(A.analyser_sujet(textes[0], textes[1:], "essai")[0])
    elif quoi == "mot" and len(textes) == 1:
        det = DCL.detecter(DCL.charger(), textes[0])
        print(f"mot code : {det.id} (« {det.indice} ») → analyses {', '.join(det.analyses)}, si rien : {det.si_rien}"
              + (" ; interpellation" if det.nominal else "") if det else "aucun mot code : le logicien se tait")
    else:
        print(essai.__doc__)
        return 2
    return 0


def main() -> int:
    if "--aide" in sys.argv:
        print(__doc__)
        return 0
    if len(sys.argv) > 1 and sys.argv[1] == "--essai":
        return essai(sys.argv[2:])
    try:
        from dotenv import load_dotenv
        load_dotenv(DOSSIER / ".env")
    except ImportError:
        pass
    if "--verifier" in sys.argv:
        cat = A.charger_catalogue()
        try:
            cfg = DCL.charger()
            manquants = DCL.verifier_procedes(cfg, cat)
            etat_mots = (f"{len(cfg.declencheurs)} mots codes ({'actifs' if cfg.actif else 'désactivés'})"
                         + (f", PROCÉDÉS INCONNUS : {', '.join(manquants)}" if manquants else ""))
        except (OSError, ValueError, KeyError, re.error) as exc:
            etat_mots, manquants = f"declencheurs.json ILLISIBLE ({exc})", ["?"]
        print(f"Le logicien {VERSION} : {len(cat)} procédés au catalogue, {etat_mots}, discord.py {discord.__version__}, "
              f"jeton {'présent' if os.environ.get('DISCORD_TOKEN') else 'ABSENT'}.")
        return 1 if manquants else 0
    configurer_journaux()
    jeton = os.environ.get("DISCORD_TOKEN", "").strip()
    if not jeton:
        log.error("DISCORD_TOKEN absent : copiez .env.exemple en .env et collez-y le jeton du bot.")
        return 1
    brut = os.environ.get("GUILDE_ID", "").strip()
    guilde = int(brut) if brut.isdigit() else GUILDE_PAR_DEFAUT  # GUILDE_ID=0 : commandes globales
    client = creer_client(guilde)
    try:
        client.run(jeton, log_handler=None)
    except discord.LoginFailure:
        log.error("jeton refusé par Discord : vérifiez DISCORD_TOKEN dans .env (Reset Token dans le portail développeur).")
        return 1
    except discord.PrivilegedIntentsRequired:
        log.error("intention « Message Content » non activée : portail développeur > Bot > Message Content Intent.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
