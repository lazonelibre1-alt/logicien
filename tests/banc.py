"""Banc d'essai du logicien : vrais objets discord.py 2.6.4 ; seules les couches HTTP (REST et webhooks
d'interaction) sont remplacées, avec contrôle des signatures réelles.
Lancement : python tests/banc.py <dossier du bot>   → doit finir par « RÉSULTAT : tout est conforme »."""
import asyncio
import csv
import inspect
import json
import logging
import shutil
import sys
import tempfile
from pathlib import Path

SRC = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent)
tmp = Path(tempfile.mkdtemp())
shutil.copytree(SRC, tmp / "b", ignore=shutil.ignore_patterns("journaux", ".venv", "pylib", "etat.json", "__pycache__", ".git"))
sys.path.insert(0, str(tmp / "b"))
import bot  # noqa: E402
import discord  # noqa: E402
from discord.permissions import Permissions  # noqa: E402
from discord.webhook import async_ as wh  # noqa: E402

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
LOGS = []


class Capt(logging.Handler):
    def emit(self, r):
        LOGS.append(r.getMessage())


logging.getLogger().addHandler(Capt())
logging.getLogger("logicien").setLevel(logging.INFO)

ECHECS = []


def verifie(cond, libelle):
    print(("  OK   " if cond else "  ÉCHEC ") + libelle)
    if not cond:
        ECHECS.append(libelle)


GUILD, BOT_ID, APP_ID = 771360301815693352, 1600000000000000001, 1600000000000000001
DAVID, AUTRE, TIERS = 1001, 1002, 1003
SALON, MUET, FORUM, FIL = 2001, 2002, 2003, 2004
NEXT = [5000]


def sid():
    NEXT[0] += 1
    return NEXT[0]


class Reponse:
    def __init__(self, status):
        self.status, self.reason = status, "x"


NOMS = {DAVID: "David", AUTRE: "Bérénice", TIERS: "Tiers", BOT_ID: "Le logicien"}


def user(uid, bot_=False):
    return {"id": str(uid), "username": NOMS[uid], "global_name": NOMS[uid], "discriminator": "0", "avatar": None, "bot": bot_}


def msg_payload(cid, auteur, contenu, ref=None, resolu=None):
    d = {"id": str(sid()), "channel_id": str(cid), "guild_id": str(GUILD), "author": user(auteur, auteur == BOT_ID),
         "content": contenu, "timestamp": "2026-12-08T18:00:00+00:00", "edited_timestamp": None, "tts": False,
         "mention_everyone": False, "mentions": [], "mention_roles": [], "attachments": [], "embeds": [], "pinned": False, "type": 0,
         "member": {"roles": [], "joined_at": "2020-01-01T00:00:00+00:00", "deaf": False, "mute": False, "nick": None, "flags": 0}}
    if ref is not None:
        d["type"] = 19
        d["message_reference"] = {"message_id": str(ref), "channel_id": str(cid), "guild_id": str(GUILD)}
        if resolu is not None:
            d["referenced_message"] = resolu
    return d


class FauxHTTP:
    """REST : envoi, lecture d'un message, historique, enregistrement des commandes."""

    def __init__(self, vrai):
        self.vrai = vrai
        self.envois, self.messages, self.historique = [], {}, {}
        self.refus_envoi = {}          # salon -> (status, code, seulement_si_citation)
        self.refus_historique = set()
        self.commandes = None
        self.refus_commandes = False
        self.suppressions, self.refus_suppression = [], False

    async def delete_message(self, channel_id, message_id, *, reason=None):
        inspect.signature(self.vrai.delete_message).bind(channel_id, message_id, reason=reason)
        if self.refus_suppression:
            raise discord.Forbidden(Reponse(403), {"code": 50013, "message": "Missing Permissions"})
        self.suppressions.append((int(channel_id), int(message_id)))

    async def send_message(self, channel_id, *, params):
        inspect.signature(self.vrai.send_message).bind(channel_id, params=params)
        payload = dict(params.payload or {})
        r = self.refus_envoi.get(int(channel_id))
        if r and (r[2] is None or r[2] == ("message_reference" in payload)):
            exc = discord.Forbidden if r[0] == 403 else discord.HTTPException
            raise exc(Reponse(r[0]), {"code": r[1], "message": "refus"})
        self.envois.append((int(channel_id), payload))
        d = msg_payload(int(channel_id), BOT_ID, payload.get("content", ""))
        self.messages[int(d["id"])] = d
        return d

    async def get_message(self, channel_id, message_id):
        inspect.signature(self.vrai.get_message).bind(channel_id, message_id)
        d = self.messages.get(int(message_id))
        if d is None or int(d["channel_id"]) != int(channel_id):
            raise discord.NotFound(Reponse(404), {"code": 10008, "message": "Unknown Message"})
        return d

    async def logs_from(self, channel_id, limit, before=None, after=None, around=None):
        inspect.signature(self.vrai.logs_from).bind(channel_id, limit, before=before, after=after, around=around)
        if int(channel_id) in self.refus_historique:
            raise discord.Forbidden(Reponse(403), {"code": 50001, "message": "Missing Access"})
        tous = sorted(self.historique.get(int(channel_id), []), key=lambda d: int(d["id"]))
        if before is not None:
            tous = [d for d in tous if int(d["id"]) < int(before)]
        return list(reversed(tous[-limit:]))

    async def bulk_upsert_guild_commands(self, application_id, guild_id, payload):
        inspect.signature(self.vrai.bulk_upsert_guild_commands).bind(application_id, guild_id, payload)
        if self.refus_commandes:
            raise discord.Forbidden(Reponse(403), {"code": 50001, "message": "Missing Access"})
        self.commandes = (int(application_id), int(guild_id), payload)
        base = {"description": "", "default_member_permissions": None, "dm_permission": True, "nsfw": False}
        return [{**base, **p, "id": str(sid()), "application_id": str(application_id), "guild_id": str(guild_id), "version": "1"}
                for p in payload]


class FauxWebhook:
    """Réponses aux interactions (couche webhook de discord.py)."""
    vrais = {n: getattr(wh.AsyncWebhookAdapter, n) for n in ("create_interaction_response", "edit_original_interaction_response")}

    def __init__(self):
        self.reponses, self.editions = [], []

    def installer(self):
        faux = self

        async def create_interaction_response(self_, interaction_id, token, *, session, proxy=None, proxy_auth=None, params):
            inspect.signature(FauxWebhook.vrais["create_interaction_response"]).bind(
                self_, interaction_id, token, session=session, proxy=proxy, proxy_auth=proxy_auth, params=params)
            faux.reponses.append(params.payload)
            return {"interaction": {"id": str(interaction_id), "type": 2, "activity_instance_id": None,
                                    "response_message_id": None, "response_message_loading": False, "response_message_ephemeral": False}}

        async def edit_original_interaction_response(self_, application_id, token, *, session, proxy=None, proxy_auth=None,
                                                     payload=None, multipart=None, files=None):
            inspect.signature(FauxWebhook.vrais["edit_original_interaction_response"]).bind(
                self_, application_id, token, session=session, proxy=proxy, proxy_auth=proxy_auth, payload=payload,
                multipart=multipart, files=files)
            faux.editions.append(payload)
            return msg_payload(SALON, BOT_ID, payload.get("content", ""))

        wh.AsyncWebhookAdapter.create_interaction_response = create_interaction_response
        wh.AsyncWebhookAdapter.edit_original_interaction_response = edit_original_interaction_response


FAUX_WH = FauxWebhook()
FAUX_WH.installer()


def construire():
    bot.FICHIER_ETAT = tmp / "b" / "etat.json"
    if bot.FICHIER_ETAT.exists():
        bot.FICHIER_ETAT.unlink()
    client = bot.creer_client(GUILD)
    st = client._connection
    st.user = discord.ClientUser(state=st, data=user(BOT_ID, True))
    st.application_id = APP_ID
    tout = Permissions(view_channel=True, send_messages=True, read_message_history=True, send_messages_in_threads=True).value

    def salon(cid, nom, type_=0):
        return {"id": str(cid), "type": type_, "name": nom, "position": 0, "permission_overwrites": [], "guild_id": str(GUILD)}

    fil = {"id": str(FIL), "guild_id": str(GUILD), "parent_id": str(FORUM), "owner_id": str(DAVID), "name": "Faut-il sortir du nucléaire ?",
           "type": 11, "thread_metadata": {"archived": False, "auto_archive_duration": 1440, "archive_timestamp": "2026-12-08T00:00:00+00:00", "locked": False},
           "message_count": 10, "member_count": 3, "rate_limit_per_user": 0}
    data = {"id": str(GUILD), "name": "La Zone Libre", "icon": None, "owner_id": str(TIERS), "features": [], "member_count": 3,
            "roles": [{"id": str(GUILD), "name": "@everyone", "permissions": str(tout), "position": 0, "color": 0, "hoist": False,
                       "managed": False, "mentionable": False}],
            "channels": [salon(SALON, "général"), salon(MUET, "annonces"), salon(FORUM, "controverse", 15)],
            "members": [{"user": user(BOT_ID, True), "roles": [], "joined_at": "2020-01-01T00:00:00+00:00", "deaf": False, "mute": False, "flags": 0}],
            "emojis": [], "stickers": [], "threads": [fil], "voice_states": [], "presences": []}
    st._add_guild_from_data(data)
    faux = FauxHTTP(client.http)
    for n in ("send_message", "get_message", "logs_from", "bulk_upsert_guild_commands", "delete_message"):
        setattr(client.http, n, getattr(faux, n))
    return client, st, faux


def poser(faux, cid, auteur, texte, ref=None, resolu=None, historique=True):
    d = msg_payload(cid, auteur, texte, ref, resolu)
    faux.messages[int(d["id"])] = d
    if historique:
        faux.historique.setdefault(cid, []).append(d)
    return d


async def ecrire(client, st, faux, cid, auteur, texte, ref=None, resolu=None):
    d = poser(faux, cid, auteur, texte, ref, resolu)
    ch = st._get_guild(GUILD).get_channel_or_thread(cid)
    m = discord.Message(state=st, channel=ch, data=d)
    LOGS.clear()
    await client.on_message(m)
    return m


def interaction(st, nom, cible, auteur=DAVID, cid=SALON):
    data = {"id": str(sid()), "application_id": str(APP_ID), "type": 2, "token": "jeton-interaction", "version": 1,
            "guild_id": str(GUILD), "channel_id": str(cid),
            "channel": {"id": str(cid), "type": 0, "name": "général", "guild_id": str(GUILD), "position": 0, "permission_overwrites": []},
            "member": {"user": user(auteur), "roles": [], "joined_at": "2020-01-01T00:00:00+00:00", "deaf": False, "mute": False,
                       "flags": 0, "permissions": str(Permissions.all().value)},
            "app_permissions": str(Permissions.all().value), "locale": "fr", "guild_locale": "fr", "entitlements": [],
            "authorizing_integration_owners": {"0": str(GUILD)}, "context": 0, "attachment_size_limit": 10485760,
            "data": {"id": str(sid()), "name": nom, "type": 3, "guild_id": str(GUILD), "target_id": cible["id"],
                     "resolved": {"messages": {cible["id"]: cible}}}}
    return discord.Interaction(data=data, state=st)


def lire_csv(nom):
    chemin = bot.DOSSIER_JOURNAUX / nom
    if not chemin.exists():
        return []
    with chemin.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def dernier(faux):
    return faux.envois[-1][1] if faux.envois else {}


async def main():
    bot.DOSSIER_JOURNAUX = tmp / "b" / "journaux"
    print(f"discord.py {discord.__version__}, Python {sys.version.split()[0]}")

    print("== 1. Démarrage : enregistrement des 5 commandes contextuelles")
    c, st, f = construire()
    LOGS.clear()
    await c.setup_hook()
    verifie(f.commandes is not None and f.commandes[1] == GUILD, "commandes enregistrées sur La Zone Libre")
    noms = [p["name"] for p in f.commandes[2]]
    verifie(noms == ["Réponse à côté", "Contre-exemple ou tendance", "Rappeler le sujet", "Analogie ou dichotomie", "Procédé rhétorique"], f"noms : {noms}")
    verifie(all(p["type"] == 3 for p in f.commandes[2]), "type 3 (commande sur message)")
    verifie(all(1 <= len(n) <= 32 for n in noms), "noms de 1 à 32 caractères (limite Discord)")
    c2, st2, f2 = construire(); f2.refus_commandes = True; LOGS.clear()
    await c2.setup_hook()
    verifie(any("applications.commands" in l for l in LOGS), "refus d'enregistrement : expliqué, sans plantage")

    print("== 2. Commandes en texte : aide, liste, procédé nommé")
    c, st, f = construire()
    await ecrire(c, st, f, SALON, DAVID, "!logicien")
    verifie("Le logicien" in dernier(f).get("content", "") and "Applications" in dernier(f)["content"], "!logicien → aide")
    p = dernier(f)
    verifie(p.get("allowed_mentions", {}).get("parse") == [] and p["allowed_mentions"].get("replied_user") is False, "aucune notification (mentions coupées)")
    await ecrire(c, st, f, SALON, AUTRE, "!procedes")
    verifie("`pente-glissante`" in dernier(f)["content"], "!procedes → liste")
    n = len(f.envois)
    await ecrire(c, st, f, SALON, AUTRE, "!quiz")
    verifie(len(f.envois) == n, "commande inconnue (celle du mage) : ignorée")

    print("== 3. !acote en réponse (message cité résolu)")
    c, st, f = construire()
    q = poser(f, SALON, AUTRE, "Faut-il augmenter le SMIC ?")
    r = poser(f, SALON, TIERS, "En 2023 le SMIC a augmenté de 6 % selon l'INSEE.", ref=q["id"], resolu=q)
    await ecrire(c, st, f, SALON, DAVID, "!acote", ref=r["id"], resolu=r)
    t = dernier(f).get("content", "")
    verifie("normative" in t and "Bérénice" in t and "Tiers" in t, "décalage norme → fait, auteurs nommés sans mention")
    verifie(int(dernier(f)["message_reference"]["message_id"]) > 0, "réponse citant la commande")
    lignes = lire_csv("interventions.csv")
    verifie(lignes and lignes[-1]["code"] == "acote:norme>fait" and lignes[-1]["id_source"] == q["id"] and lignes[-1]["voie"] == "texte", "journal : code, source, voie")

    print("== 4. !tendance : message cité non résolu → lu par l'API")
    c, st, f = construire()
    e = poser(f, SALON, AUTRE, "30 % des gens ont des problèmes de dos après 40 ans")
    o = poser(f, SALON, TIERS, "Oui mais je connais quelqu'un qui n'a jamais eu mal au dos", ref=e["id"])
    await ecrire(c, st, f, SALON, DAVID, "!tendance", ref=o["id"])
    t = dernier(f).get("content", "")
    verifie("70 %" in t and "statistique" in t, "énoncé statistique, complément 70 % calculé")
    verifie(lire_csv("interventions.csv")[-1]["code"] == "tendance:nature=statistique,cas=oui,diagnostic=cas_contre_tendance", "code journalisé")

    print("== 5. !tendance sans réponse Discord : énoncé retrouvé dans l'historique")
    c, st, f = construire()
    poser(f, SALON, AUTRE, "Les fumeurs ont 15 fois plus de risques de cancer du poumon.")
    poser(f, SALON, TIERS, "bonjour à tous")
    await ecrire(c, st, f, SALON, TIERS, "Mon grand-père a fumé toute sa vie et il est mort à 95 ans.")
    await ecrire(c, st, f, SALON, DAVID, "!tendance")
    verifie("Les fumeurs ont 15 fois plus" in dernier(f).get("content", ""), "énoncé retrouvé en remontant l'historique")

    print("== 6. Délai par membre et plafond horaire")
    c, st, f = construire()
    poser(f, SALON, AUTRE, "Interdire le voile, c'est comme interdire la croix.")
    await ecrire(c, st, f, SALON, DAVID, "!analogie")
    n = len(f.envois)
    await ecrire(c, st, f, SALON, DAVID, "!analogie")
    verifie(len(f.envois) == n and any("Patientez" in l for l in LOGS), "2e demande du même membre en moins de 15 s : ignorée, journalisée")
    await ecrire(c, st, f, SALON, AUTRE, "!analogie")
    verifie(len(f.envois) == n + 1, "un autre membre peut demander aussitôt")
    c.logicien.limiteur.plafond = 2
    await ecrire(c, st, f, SALON, TIERS, "!analogie")
    verifie(len(f.envois) == n + 1, "plafond horaire atteint : plus d'analyse")

    print("== 7. Sujet : fixer, rappeler, mesurer la dérive, effacer")
    c, st, f = construire()
    await ecrire(c, st, f, SALON, DAVID, "!sujet")
    verifie("Aucun sujet" in dernier(f).get("content", ""), "salon sans sujet : explication")
    await ecrire(c, st, f, SALON, DAVID, "!sujet Faut-il sortir du nucléaire en France ?")
    verifie("Sujet fixé pour 12 h" in dernier(f)["content"], "sujet fixé (12 h)")
    verifie(json.loads(bot.FICHIER_ETAT.read_text(encoding="utf-8"))["sujets"][str(SALON)]["texte"].startswith("Faut-il"), "etat.json écrit")
    for x in ["Macron a menti sur les retraites", "les retraites à 64 ans c'est une honte", "Macron démission",
              "les retraites encore et toujours", "Macron ne comprend rien aux retraites", "la réforme des retraites passée en force"]:
        poser(f, SALON, AUTRE, x)
    c.logicien.limiteur.dernier.clear()
    await ecrire(c, st, f, SALON, TIERS, "!sujet")
    t = dernier(f).get("content", "")
    verifie("Faut-il sortir du nucléaire" in t and "éloigné" in t and "retraites" in t, "dérive mesurée, termes nouveaux cités")
    verifie(lire_csv("interventions.csv")[-1]["code"].startswith("sujet:derive=oui"), "code sujet:derive=oui")
    verifie("Le message de" not in t, "« !sujet » seul : pas de comparaison avec la commande elle-même")
    c2 = bot.Etat(bot.FICHIER_ETAT)
    verifie(c2.sujet(SALON, False) is not None, "sujet relu après redémarrage")
    c2.sujets[str(SALON)]["ts"] -= 13 * 3600
    verifie(c2.sujet(SALON, False) is None, "sujet de salon expiré après 12 h")
    await ecrire(c, st, f, SALON, AUTRE, "!sujet effacer")
    verifie("Sujet effacé" in dernier(f)["content"] and str(SALON) not in json.loads(bot.FICHIER_ETAT.read_text(encoding="utf-8"))["sujets"], "sujet effacé")

    print("== 8. Sujet dans un fil de forum : titre + premier message ; droits")
    c, st, f = construire()
    poser(f, FIL, DAVID, "Je pose la question du nucléaire civil : faut-il en sortir, oui ou non ?", historique=False)
    f.messages[FIL] = dict(f.messages.popitem()[1], id=str(FIL))  # le premier message d'un fil de forum a l'id du fil
    for x in ["Le PSG a gagné hier", "Mbappé est parti au Real", "le foot français est mort", "Le PSG va encore perdre en Ligue des champions", "le PSG et le Real"]:
        poser(f, FIL, AUTRE, x)
    await ecrire(c, st, f, FIL, TIERS, "!sujet")
    t = dernier(f).get("content", "")
    verifie("titre et premier message du fil" in t and "nucléaire civil" in t, "titre et premier message du fil lus")
    verifie("éloigné" in t, "dérive repérée dans le fil")
    await ecrire(c, st, f, FIL, AUTRE, "!sujet Parlons foot")
    verifie("seul son auteur ou un modérateur" in dernier(f)["content"], "fil : un membre quelconque ne peut pas changer le sujet")
    await ecrire(c, st, f, FIL, DAVID, "!sujet Faut-il sortir du nucléaire civil ?")
    verifie(dernier(f)["content"].startswith("Sujet fixé :"), "fil : l'auteur du fil peut fixer le sujet (sans expiration)")

    print("== 9. Commandes contextuelles (interactions)")
    c, st, f = construire()
    FAUX_WH.reponses.clear(); FAUX_WH.editions.clear()
    q = poser(f, SALON, AUTRE, "Pourquoi l'inflation a-t-elle augmenté en 2022 ?")
    r = poser(f, SALON, TIERS, "T'es vraiment un abruti toi.", ref=q["id"], resolu=q)
    await c.arbre._call(interaction(st, "Réponse à côté", r))
    verifie(FAUX_WH.reponses and FAUX_WH.reponses[0]["type"] == 5, "accusé de réception différé (type 5)")
    verifie(FAUX_WH.editions and "vise la personne" in FAUX_WH.editions[-1]["content"], "analyse publiée par édition de la réponse")
    verifie(FAUX_WH.editions[-1].get("allowed_mentions", {}).get("parse") == [], "aucune mention")
    l = lire_csv("interventions.csv")[-1]
    verifie(l["voie"] == "menu" and l["code"] == "acote:personne" and l["id_reponse_bot"].isdigit(), "journal : voie menu, id de la réponse du bot")
    await c.arbre._call(interaction(st, "Procédé rhétorique", r))
    verifie(FAUX_WH.reponses[-1].get("data", {}).get("flags") == 64 and "Patientez" in FAUX_WH.reponses[-1]["data"]["content"], "délai : message éphémère")
    vide = poser(f, SALON, AUTRE, "")
    await c.arbre._call(interaction(st, "Procédé rhétorique", vide, auteur=AUTRE))
    verifie("pas de texte" in FAUX_WH.reponses[-1]["data"]["content"], "message sans texte (image) : éphémère")
    for nom, texte, attendu in [("Contre-exemple ou tendance", "Tous les politiques sont corrompus", "Analyse de l'énoncé seul"),
                                ("Analogie ou dichotomie", "Soit on ferme les frontières, soit on accepte tout.", "Alternative"),
                                ("Procédé rhétorique", "Tout le monde sait que c'est vrai.", "Appel à la popularité"),
                                ("Rappeler le sujet", "on parle de quoi déjà", "Aucun sujet")]:
        c.logicien.limiteur.dernier.clear()
        m = poser(f, SALON, AUTRE, texte)
        await c.arbre._call(interaction(st, nom, m, auteur=TIERS))
        verifie(attendu in FAUX_WH.editions[-1]["content"], f"menu « {nom} » → {attendu}")

    print("== 10. Retours : réactions et !erreur")
    c, st, f = construire()
    q = poser(f, SALON, AUTRE, "Faut-il augmenter le SMIC ?")
    r = poser(f, SALON, TIERS, "Oui, parce que les prix montent.", ref=q["id"], resolu=q)
    await ecrire(c, st, f, SALON, DAVID, "!acote", ref=r["id"], resolu=r)
    rep_id = int(f.envois[-1] and list(f.messages)[-1])
    for emoji, auteur_msg, qui in [("👎", BOT_ID, AUTRE), ("👍", BOT_ID, TIERS), ("🤔", BOT_ID, DAVID), ("🔥", BOT_ID, AUTRE), ("👎", AUTRE, TIERS), ("👎", BOT_ID, BOT_ID)]:
        ev = discord.RawReactionActionEvent({"message_id": str(rep_id), "channel_id": str(SALON), "user_id": str(qui), "guild_id": str(GUILD),
                                             "message_author_id": str(auteur_msg), "burst": False, "type": 0},
                                            discord.PartialEmoji(name=emoji), "REACTION_ADD")
        await c.on_raw_reaction_add(ev)
    ret = lire_csv("retours.csv")
    verifie([(x["emoji"], x["sens"]) for x in ret] == [("👎", "a_cote"), ("👍", "juste"), ("🤔", "discutable")], f"seuls 👎 👍 🤔 sur le bot, par un humain : {[(x['emoji'], x['sens']) for x in ret]}")
    bot_msg = f.messages[rep_id]
    await ecrire(c, st, f, SALON, AUTRE, "!erreur la réponse était pertinente, il a dit oui", ref=rep_id, resolu=bot_msg)
    ret = lire_csv("retours.csv")
    verifie(ret[-1]["emoji"] == "!erreur" and "pertinente" in ret[-1]["commentaire"] and "noté" in dernier(f)["content"], "!erreur journalisé et remercié")
    await ecrire(c, st, f, SALON, AUTRE, "!erreur pas clair")
    verifie("en répondant" in dernier(f)["content"], "!erreur sans réponse à une analyse : mode d'emploi")

    print("== 11. Pannes Discord : droits, historique illisible, message cité supprimé")
    c, st, f = construire()
    f.refus_envoi[MUET] = (403, 50013, None)
    poser(f, MUET, AUTRE, "Soit tu es avec nous, soit tu es contre nous.")
    LOGS.clear()
    await ecrire(c, st, f, MUET, DAVID, "!analogie")
    verifie(any("interdite" in l for l in LOGS), "salon sans droit d'écrire : journalisé, pas de plantage")
    verifie(lire_csv("interventions.csv")[-1]["id_reponse_bot"] == "", "intervention journalisée sans id de réponse")
    c, st, f = construire()
    f.refus_envoi[SALON] = (400, 50035, True)
    poser(f, SALON, AUTRE, "C'est comme si on interdisait les voitures.")
    await ecrire(c, st, f, SALON, DAVID, "!analogie")
    verifie(f.envois and "message_reference" not in dernier(f) and "Analogie" in dernier(f)["content"], "citation refusée : envoi simple")
    c, st, f = construire()
    f.refus_historique.add(SALON)
    m = poser(f, SALON, AUTRE, "n'importe quoi")
    await c.arbre._call(interaction(st, "Réponse à côté", m))
    verifie("Je ne retrouve pas" in FAUX_WH.editions[-1]["content"], "historique illisible : explication au lieu d'un plantage")
    c.logicien.limiteur.dernier.clear()
    m = poser(f, SALON, AUTRE, "je réponds à un message supprimé", ref=999999)
    await c.arbre._call(interaction(st, "Réponse à côté", m))
    verifie("Je ne retrouve pas" in FAUX_WH.editions[-1]["content"], "message cité supprimé (404) : explication")

    print("== 12. Textes extrêmes : longueur, mentions, code")
    c, st, f = construire()
    long_ = "Faut-il " + "vraiment " * 600 + "?"
    q = poser(f, SALON, AUTRE, long_)
    r = poser(f, SALON, TIERS, "<@1001> <@&5> @everyone ```code``` " + "blabla " * 500, ref=q["id"], resolu=q)
    await ecrire(c, st, f, SALON, DAVID, "!acote", ref=r["id"], resolu=r)
    t = dernier(f).get("content", "")
    verifie(0 < len(t) <= 2000, f"réponse bornée à 2 000 caractères ({len(t)})")
    verifie(dernier(f)["allowed_mentions"].get("parse") == [], "@everyone cité sans effet (mentions coupées)")
    c.logicien.limiteur.dernier.clear()
    await ecrire(c, st, f, SALON, AUTRE, "!procede autorite", ref=q["id"], resolu=q)
    verifie("Appel à l'autorité" in dernier(f)["content"], "!procede <nom> en réponse : fiche du procédé")
    c.logicien.limiteur.dernier.clear()
    await ecrire(c, st, f, SALON, TIERS, "!procede zzz", ref=q["id"], resolu=q)
    verifie("Procédé inconnu" in dernier(f)["content"], "!procede inconnu : liste proposée")

    print("== 13. Mots codes : intervention spontanée en réponse")
    c, st, f = construire()
    orig = poser(f, SALON, AUTRE, "Je pense qu'il faudrait mieux encadrer les loyers dans les grandes villes.")
    refo = poser(f, SALON, TIERS, "Donc tu veux qu'on interdise aux gens de louer leur appartement, c'est ça ?", ref=orig["id"], resolu=orig)
    declen = await ecrire(c, st, f, SALON, AUTRE, "Bel homme de paille.", ref=refo["id"], resolu=refo)
    t = dernier(f).get("content", "")
    verifie(t.startswith("-# Intervention spontanée : « homme de paille »") and "Homme de paille" in t, "« homme de paille » → fiche du procédé, en-tête explicatif")
    verifie("Propos d'origine (Bérénice)" in t and "Réplique (Tiers)" in t, "propos d'origine et réplique cités, auteurs nommés")
    verifie(int(dernier(f)["message_reference"]["message_id"]) == declen.id, "réponse au message qui contient le mot code")
    verifie(dernier(f)["allowed_mentions"].get("parse") == [] and dernier(f)["allowed_mentions"].get("replied_user") is False, "aucune notification")
    l = lire_csv("interventions.csv")[-1]
    verifie(l["voie"] == "spontane:homme-de-paille" and l["code"] == "procede:homme-de-paille" and l["id_cible"] == refo["id"]
            and l["id_source"] == orig["id"] and l["demandeur"] == str(AUTRE), "journal : voie spontane:<mot code>, cible, source, membre")
    n = len(f.envois)
    autre = poser(f, SALON, AUTRE, "Toi tu es vraiment un idiot complet, on ne discute pas avec toi.")
    await ecrire(c, st, f, SALON, DAVID, "Ad hominem.", ref=autre["id"], resolu=autre)
    verifie(len(f.envois) == n and any("délai du salon" in x for x in LOGS), "2e mot code dans le même salon : silence (délai du salon), journalisé")
    c.logicien.garde.salons.clear()
    await ecrire(c, st, f, SALON, DAVID, "Ad hominem.", ref=autre["id"], resolu=autre)
    verifie(len(f.envois) == n + 1 and "Attaque contre la personne" in dernier(f)["content"], "délai écoulé : intervention")
    c.logicien.garde.salons.clear(); c.logicien.garde.membres.clear()
    await ecrire(c, st, f, SALON, TIERS, "Oui, ad hominem.", ref=autre["id"], resolu=autre)
    verifie(len(f.envois) == n + 1 and any("déjà examiné" in x for x in LOGS), "même message visé : jamais deux fois")
    verifie(c.logicien.garde.salons == {} , "place rendue quand rien n'est publié")
    await ecrire(c, st, f, SALON, TIERS, "Ce n'est pas un homme de paille, c'est ce que tu as écrit.", ref=refo["id"], resolu=refo)
    verifie(len(f.envois) == n + 1, "mot code nié (« ce n'est pas un homme de paille ») : silence")
    analyse_bot = poser(f, SALON, BOT_ID, "**Procédé rhétorique ?** analyse du logicien")
    await ecrire(c, st, f, SALON, TIERS, "Sophisme !", ref=analyse_bot["id"], resolu=analyse_bot)
    verifie(len(f.envois) == n + 1, "mot code en réponse à un bot : silence")
    m_bot = msg_payload(SALON, BOT_ID, "C'est un sophisme, je le sens.")
    await c.on_message(discord.Message(state=st, channel=st._get_guild(GUILD).get_channel(SALON), data=m_bot))
    verifie(len(f.envois) == n + 1, "message d'un bot (le mage) contenant un mot code : ignoré")

    print("== 14. Mots codes : choix de l'analyse, silence si rien")
    c, st, f = construire()
    q = poser(f, SALON, AUTRE, "Faut-il augmenter le SMIC ?")
    r = poser(f, SALON, TIERS, "En 2023 le SMIC a augmenté de 6 % selon l'INSEE.", ref=q["id"], resolu=q)
    await ecrire(c, st, f, SALON, AUTRE, "Réponds à la question.", ref=r["id"], resolu=r)
    t = dernier(f).get("content", "")
    verifie("Réponse à côté" in t and "normative" in t, "« réponds à la question » → analyse de la réponse à côté")
    verifie(lire_csv("interventions.csv")[-1]["code"] == "acote:norme>fait", "code acote:norme>fait")
    c.logicien.garde.salons.clear(); c.logicien.garde.membres.clear()
    n, pubs = len(f.envois), len(c.logicien.garde.publications)
    a = poser(f, SALON, DAVID, "Les impôts financent les services publics depuis toujours.")
    b = poser(f, SALON, TIERS, "Le PSG a encore perdu hier soir contre Marseille, quelle honte.", ref=a["id"], resolu=a)
    await ecrire(c, st, f, SALON, AUTRE, "Tu esquives.", ref=b["id"], resolu=b)
    verifie(len(f.envois) == n and any("rien de relevé" in x for x in LOGS), "seulement « aucun terme commun » sans question au départ : silence")
    verifie(SALON not in c.logicien.garde.salons and len(c.logicien.garde.publications) == pubs, "silence : délai et plafond non consommés")
    s1 = poser(f, SALON, DAVID, "Le nucléaire est une énergie pilotable et bas carbone, à la différence de l'éolien.")
    await ecrire(c, st, f, SALON, AUTRE, "C'est un sophisme.", ref=s1["id"], resolu=s1)
    t = dernier(f).get("content", "")
    verifie("lequel ?" in t and "`homme-de-paille`" in t and lire_csv("interventions.csv")[-1]["code"] == "precision:sophisme",
            "« sophisme » sans marqueur repéré : le logicien demande lequel")
    c.logicien.garde.salons.clear(); c.logicien.garde.membres.clear()
    g = poser(f, SALON, DAVID, "Les jeunes ne veulent plus travailler, c'est connu.")
    await ecrire(c, st, f, SALON, AUTRE, "Tu généralises.", ref=g["id"], resolu=g)
    t = dernier(f).get("content", "")
    verifie("Contre-exemple ou tendance" in t and "générique" in t, "« tu généralises » sur une généralité : analyse de l'énoncé")
    c.logicien.garde.salons.clear(); c.logicien.garde.membres.clear()
    sd = poser(f, SALON, DAVID, "Soit on ferme toutes les centrales, soit on accepte une catastrophe tous les dix ans.")
    await ecrire(c, st, f, SALON, AUTRE, "Faux dilemme.")
    t = dernier(f).get("content", "")
    verifie("Alternative" in t and lire_csv("interventions.csv")[-1]["id_cible"] == sd["id"], "mot code court sans réponse Discord : message précédent visé")
    c.logicien.garde.salons.clear(); c.logicien.garde.membres.clear()
    n = len(f.envois)
    poser(f, SALON, DAVID, "Soit on ferme toutes les centrales, soit on accepte une catastrophe tous les dix ans, encore une fois.")
    await ecrire(c, st, f, SALON, AUTRE, "Faux dilemme. " + "Je développe longuement mon objection sur plusieurs lignes. " * 5)
    verifie(len(f.envois) == n, "mot code dans un long message sans réponse Discord : silence (cible incertaine)")

    print("== 15. Limites : salons exclus, pause des modérateurs, plafonds, droits")
    c, st, f = construire()
    c.logicien.config.salons_exclus.add(MUET)
    x = poser(f, MUET, DAVID, "Tout le monde sait que c'est vrai, la majorité ne peut pas se tromper.")
    await ecrire(c, st, f, MUET, AUTRE, "Ad populum.", ref=x["id"], resolu=x)
    verifie(not f.envois and any("salon exclu" in l for l in LOGS), "salon exclu : silence")
    await ecrire(c, st, f, SALON, AUTRE, "!logicien pause")
    verifie("Seuls les modérateurs" in dernier(f).get("content", ""), "pause refusée à un membre sans droit de modération")
    await ecrire(c, st, f, SALON, TIERS, "!logicien pause 2")
    verifie("pour 2 h" in dernier(f)["content"], "pause de 2 h par un modérateur")
    verifie(str(SALON) in json.loads(bot.FICHIER_ETAT.read_text(encoding="utf-8"))["pauses"], "pause écrite dans etat.json")
    n = len(f.envois)
    y = poser(f, SALON, DAVID, "Tout le monde sait que c'est vrai, la majorité ne peut pas se tromper.")
    await ecrire(c, st, f, SALON, AUTRE, "Ad populum.", ref=y["id"], resolu=y)
    verifie(len(f.envois) == n and any("en pause" in l for l in LOGS), "salon en pause : silence")
    verifie(bot.Etat(bot.FICHIER_ETAT).en_pause(SALON), "pause relue après redémarrage")
    await ecrire(c, st, f, SALON, DAVID, "!logicien pause toujours")
    verifie("Seuls les modérateurs" in dernier(f)["content"], "membre ordinaire : refus")
    await ecrire(c, st, f, SALON, TIERS, "!logicien pause toujours")
    verifie("sans limite de durée" in dernier(f)["content"] and json.loads(bot.FICHIER_ETAT.read_text(encoding="utf-8"))["pauses"][str(SALON)] == 0, "pause sans limite")
    await ecrire(c, st, f, SALON, TIERS, "!logicien pause abc")
    verifie("Usage" in dernier(f)["content"], "durée illisible : mode d'emploi")
    await ecrire(c, st, f, SALON, TIERS, "!logicien reprise")
    verifie("reprend" in dernier(f)["content"] and str(SALON) not in json.loads(bot.FICHIER_ETAT.read_text(encoding="utf-8"))["pauses"], "reprise")
    c.logicien.etat.pause(FORUM, None)
    z = poser(f, FIL, DAVID, "Tout le monde sait que c'est vrai, la majorité ne peut pas se tromper.")
    n = len(f.envois)
    await ecrire(c, st, f, FIL, AUTRE, "Ad populum.", ref=z["id"], resolu=z)
    verifie(len(f.envois) == n, "fil d'un forum en pause : silence (pause héritée du salon parent)")
    c.logicien.etat.pause(FORUM, 0)
    await ecrire(c, st, f, SALON, AUTRE, "Ad populum.", ref=y["id"], resolu=y)
    verifie(len(f.envois) == n + 1 and "Appel à la popularité" in dernier(f)["content"], "après la reprise : intervention")
    c.logicien.garde.limites = dict(c.logicien.garde.limites, par_heure=1)
    c.logicien.garde.salons.clear(); c.logicien.garde.membres.clear()
    w = poser(f, FIL, DAVID, "Tu dis ça parce que tu es payé par le lobby nucléaire, évidemment.")
    await ecrire(c, st, f, FIL, TIERS, "Procès d'intention.", ref=w["id"], resolu=w)
    verifie(len(f.envois) == n + 1 and any("plafond horaire" in l for l in LOGS), "plafond horaire : silence")
    c.logicien.garde.limites = dict(c.logicien.garde.limites, par_heure=6, par_jour=1)
    await ecrire(c, st, f, FIL, TIERS, "Procès d'intention.", ref=w["id"], resolu=w)
    verifie(len(f.envois) == n + 1 and any("plafond quotidien" in l for l in LOGS), "plafond quotidien : silence")
    c, st, f = construire()
    f.refus_envoi[MUET] = (403, 50013, None)
    v = poser(f, MUET, DAVID, "Tu dis ça parce que tu es payé par le lobby nucléaire, évidemment.")
    await ecrire(c, st, f, MUET, TIERS, "Procès d'intention.", ref=v["id"], resolu=v)
    verifie(any("interdite" in l for l in LOGS) and MUET in c.logicien.garde.salons, "écriture interdite : journalisé, place gardée (pas d'essais en boucle)")
    vieux = msg_payload(SALON, DAVID, "Tu dis ça parce que tu es payé par le lobby nucléaire, évidemment.")
    vieux["id"] = str(((1765000000000 - 1420070400000) << 22))
    f.messages[int(vieux["id"])] = vieux
    recent = msg_payload(SALON, TIERS, "Procès d'intention.", ref=vieux["id"], resolu=vieux)
    recent["id"] = str(((1765000000000 + 4 * 3600 * 1000 - 1420070400000) << 22))
    LOGS.clear(); c.logicien.garde.membres.clear()
    await c.on_message(discord.Message(state=st, channel=st._get_guild(GUILD).get_channel(SALON), data=recent))
    verifie(not [e for e in f.envois if e[0] == SALON] and any("aucun message visé" in l for l in LOGS), "message visé vieux de plus de 3 h : silence")

    print("== 15 bis. !logicien dire : texte publié tel quel, commande effacée")
    c, st, f = construire()
    luc = poser(f, FIL, AUTRE, "from Claude, parce que flemme")
    dire = "!logicien dire  LUC JE SUIS AUSSI TON PERE, nous sommes un couple woke avec le mage\n\nLe mensonge ici n'est pas possible !!!!! <@1002> @everyone"
    attendu = "LUC JE SUIS AUSSI TON PERE, nous sommes un couple woke avec le mage\n\nLe mensonge ici n'est pas possible !!!!! <@1002> @everyone"
    bot.AUTEURS_DIRE = {DAVID}
    cmd = await ecrire(c, st, f, FIL, DAVID, dire, ref=luc["id"], resolu=luc)
    p_ = dernier(f)
    verifie(len(f.envois) == 1 and p_["content"] == attendu, "dire : texte recopié à l'identique (casse, sauts de ligne, ponctuation)")
    verifie(str(p_.get("message_reference", {}).get("message_id")) == luc["id"], "dire : en réponse au message cité")
    verifie(p_.get("allowed_mentions") == {"parse": [], "replied_user": False}, "dire : aucune mention ni notification")
    verifie(f.suppressions == [(FIL, cmd.id)], "dire : commande effacée")
    await ecrire(c, st, f, SALON, AUTRE, "!logicien dire coucou")
    verifie("Seuls les modérateurs" in dernier(f)["content"] and "coucou" not in dernier(f)["content"] and len(f.suppressions) == 1, "dire : refusé à un membre ordinaire")
    await ecrire(c, st, f, SALON, TIERS, "!Logicien Dire Bonjour à tous.")
    verifie(dernier(f)["content"] == "Bonjour à tous." and "message_reference" not in dernier(f), "dire : modérateur, sans citation : message simple")
    await ecrire(c, st, f, SALON, TIERS, "!logicien dire   ")
    verifie("Usage" in dernier(f)["content"], "dire : texte vide : mode d'emploi")
    f.refus_suppression = True
    n = len(f.envois)
    await ecrire(c, st, f, SALON, DAVID, "!logicien dire Essai.")
    verifie(len(f.envois) == n + 1 and any("non effacée" in l for l in LOGS), "dire : effacement refusé : publié quand même, journalisé")
    f.refus_envoi[MUET] = (403, 50013, None)
    n = len(f.envois)
    await ecrire(c, st, f, MUET, DAVID, "!logicien dire Essai.")
    verifie(len(f.envois) == n and any("envoi impossible" in l for l in LOGS), "dire : écriture interdite : journalisé, rien d'autre")

    print("== 16. Interpellation : « Logicien, … » et mention")
    c, st, f = construire()
    c.logicien.config.salons_exclus.add(MUET)
    h = poser(f, MUET, DAVID, "Il fait beau aujourd'hui, je crois que je vais aller me promener au parc.")
    await ecrire(c, st, f, MUET, AUTRE, "Logicien, qu'en penses-tu ?", ref=h["id"], resolu=h)
    t = dernier(f).get("content", "")
    verifie(t.startswith("-# Le logicien, interpellé") and "café" in t, "interpellé sur un message sans procédé : il répond quand même (même en salon exclu)")
    verifie(lire_csv("interventions.csv")[-1]["voie"] == "appel:appel", "journal : voie appel")
    await ecrire(c, st, f, MUET, TIERS, f"<@{BOT_ID}> c'est une pétition de principe ?", ref=h["id"], resolu=h)
    verifie("Pétition de principe" in dernier(f)["content"], "mention du bot + mot code : fiche du procédé, sans délai de salon")
    n = len(f.envois)
    await ecrire(c, st, f, MUET, TIERS, f"<@{BOT_ID}> encore ?", ref=h["id"], resolu=h)
    verifie(len(f.envois) == n and any("Patientez" in l for l in LOGS), "interpellations : délai de 15 s par membre")
    c2, st2, f2 = construire()
    await ecrire(c2, st2, f2, SALON, AUTRE, "Logicien, tu es là ?")
    verifie("Répondez" in dernier(f2).get("content", ""), "interpellé sans message à examiner : mode d'emploi")
    analyse_bot = poser(f2, SALON, BOT_ID, "**Réponse à côté ?** analyse du logicien")
    await ecrire(c2, st2, f2, SALON, DAVID, "Logicien, tu te trompes !", ref=analyse_bot["id"], resolu=analyse_bot)
    verifie("!erreur" in dernier(f2).get("content", ""), "interpellé en réponse à sa propre analyse : renvoie vers 👎 et !erreur")
    await ecrire(c2, st2, f2, SALON, DAVID, "!logicien mots")
    t = dernier(f2)["content"]
    verifie("Mots codes du logicien" in t and "homme de paille" in t and "!logicien pause" in t, "!logicien mots : liste et limites")

    print("== 17. Fichier de mots codes défectueux : commandes intactes")
    chemin = tmp / "b" / "declencheurs.json"
    sauve = chemin.read_text(encoding="utf-8")
    chemin.write_text("{ pas du json", encoding="utf-8")
    LOGS.clear()
    c, st, f = construire()
    verifie(c.logicien.config is None and any("interventions spontanées désactivées" in l for l in LOGS), "fichier illisible : journalisé, mots codes désactivés")
    x = poser(f, SALON, DAVID, "Tout le monde sait que c'est vrai, la majorité ne peut pas se tromper.")
    await ecrire(c, st, f, SALON, AUTRE, "Ad populum.", ref=x["id"], resolu=x)
    verifie(not f.envois, "aucune intervention spontanée")
    await ecrire(c, st, f, SALON, AUTRE, "!procede", ref=x["id"], resolu=x)
    verifie("Appel à la popularité" in dernier(f).get("content", ""), "les commandes fonctionnent toujours")
    chemin.write_text(sauve.replace('"procede:homme-de-paille"', '"procede:inexistant"'), encoding="utf-8")
    LOGS.clear()
    c, st, f = construire()
    verifie(c.logicien.config is None and any("inexistant" in l for l in LOGS), "procédé inconnu dans declencheurs.json : refusé au démarrage")
    chemin.write_text(sauve, encoding="utf-8")

    print("== 18. Modes hors ligne de bot.py")
    import subprocess
    for args, attendu in [(["--essai", "tendance", "Tous les maires sont malhonnêtes", "Mon oncle est maire et il est honnête"], "recevable"),
                          (["--essai", "procede", "x", "pente"], "Pente glissante"), (["--verifier"], "16 procédés"),
                          (["--verifier"], "17 mots codes (actifs)"),
                          (["--essai", "mot", "Bel homme de paille."], "mot code : homme-de-paille"),
                          (["--essai", "mot", "Ce n'est pas un homme de paille."], "le logicien se tait")]:
        r = subprocess.run([sys.executable, str(tmp / "b" / "bot.py"), *args], capture_output=True, text=True, env={"PYTHONPATH": ":".join(sys.path), "PATH": "/usr/bin:/bin"})
        verifie(r.returncode == 0 and attendu in r.stdout, f"bot.py {' '.join(args[:2])} → « {attendu} »")
    r = subprocess.run([sys.executable, str(tmp / "b" / "bot.py")], capture_output=True, text=True, cwd=str(tmp),
                       env={"PYTHONPATH": ":".join(sys.path), "PATH": "/usr/bin:/bin"})
    verifie(r.returncode == 1 and "DISCORD_TOKEN absent" in r.stderr, "sans jeton : message clair, code 1")

    print()
    if ECHECS:
        print(f"RÉSULTAT : {len(ECHECS)} échec(s)")
        for e in ECHECS:
            print("  -", e)
        return 1
    print("RÉSULTAT : tout est conforme")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
