"""Mots codes du logicien : repérage, sans Discord ni dépendance (fonctions pures, testées dans tests/corpus).

Quand un membre écrit un mot code (« homme de paille », « hors sujet », « réponds à la question »…), il accuse
un autre message d'un défaut d'argumentation. En pragma-dialectique, cette accusation est elle-même un point
de vue qui doit pouvoir être défendu (F. H. van Eemeren et R. Grootendorst, *A Systematic Theory of
Argumentation*, Cambridge University Press, 2004, règle 2 : obligation de défendre). Le logicien intervient
alors de lui-même : il examine le message visé et pose les questions critiques du procédé invoqué.

Le paramétrage (mots codes, analyses, plafonds, salons exclus) est dans declencheurs.json.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import analyse as A

DOSSIER = Path(__file__).resolve().parent
ANALYSES_CONNUES = {"procede", "analogie", "tendance", "acote", "sujet"}
LIMITES_PAR_DEFAUT = {"delai_salon_secondes": 600, "delai_membre_secondes": 300, "par_heure": 6, "par_jour": 30,
                      "longueur_min_cible": 25, "longueur_max_declencheur": 800, "anciennete_max_cible_minutes": 180,
                      "messages_remontes": 10, "sans_reponse_longueur_max_declencheur": 150,
                      "sans_reponse_delai_max_secondes": 300}


@dataclass
class Declencheur:
    id: str
    rx: re.Pattern
    analyses: list[str]
    si_rien: str = "taire"
    libelle: str = ""


@dataclass
class Config:
    actif: bool
    limites: dict
    salons_exclus: set[int]
    appel: re.Pattern | None
    negation: re.Pattern | None
    exclusions: re.Pattern | None
    exclusions_apres: re.Pattern | None
    declencheurs: list[Declencheur] = field(default_factory=list)


@dataclass
class Detection:
    declencheur: Declencheur | None   # None : appel nominal sans mot code (analyse automatique)
    indice: str                        # passage reconnu, tel qu'écrit par le membre
    nominal: bool                      # le logicien est interpellé par son nom ou mentionné

    @property
    def id(self) -> str:
        return self.declencheur.id if self.declencheur else "appel"

    @property
    def analyses(self) -> list[str]:
        if self.declencheur:
            return self.declencheur.analyses
        return ["procede", "analogie", "tendance", "acote"]

    @property
    def si_rien(self) -> str:
        if self.declencheur and self.declencheur.si_rien == "preciser":
            return "preciser"
        return "repondre" if self.nominal else (self.declencheur.si_rien if self.declencheur else "taire")


def _compiler(motifs: list[str]) -> re.Pattern | None:
    return A._rx(*motifs) if motifs else None


def charger(chemin: Path | None = None) -> Config:
    """Lit declencheurs.json et vérifie sa cohérence (lève ValueError avec un message clair sinon)."""
    d = json.loads((chemin or DOSSIER / "declencheurs.json").read_text(encoding="utf-8"))
    limites = {**LIMITES_PAR_DEFAUT, **{k: int(v) for k, v in d.get("limites", {}).items()}}
    liste = []
    for x in d.get("declencheurs", []):
        for a in x["analyses"]:
            if a.split(":")[0] not in ANALYSES_CONNUES:
                raise ValueError(f"declencheurs.json : analyse inconnue « {a} » (déclencheur {x['id']})")
        if x.get("si_rien", "taire") not in ("taire", "preciser"):
            raise ValueError(f"declencheurs.json : si_rien doit valoir taire ou preciser (déclencheur {x['id']})")
        liste.append(Declencheur(id=x["id"], rx=_compiler(x["motifs"]), analyses=list(x["analyses"]),
                                 si_rien=x.get("si_rien", "taire"), libelle=x.get("libelle", x["id"])))
    return Config(actif=bool(d.get("actif", True)), limites=limites,
                  salons_exclus={int(k) for k in d.get("salons_exclus", {})},
                  appel=_compiler(d.get("appel_nominal", [])),
                  negation=re.compile(d["negation_avant"]) if d.get("negation_avant") else None,
                  exclusions=_compiler(d.get("exclusions", [])), exclusions_apres=_compiler(d.get("exclusions_apres", [])),
                  declencheurs=liste)


def verifier_procedes(config: Config, catalogue: list[dict]) -> list[str]:
    """Procédés nommés dans declencheurs.json mais absents de procedes.json (liste vide si tout va bien)."""
    ids = {s["id"] for s in catalogue}
    return [f"{d.id} → {a}" for d in config.declencheurs for a in d.analyses
            if a.startswith("procede:") and a.split(":", 1)[1] not in ids]


def _premier_recevable(rx: re.Pattern, t: str, config: Config, nominal: bool) -> re.Match | None:
    """Premier passage reconnu qui n'est ni nié juste avant (« ce n'est pas un homme de paille »), ni pris dans
    une question sur le terme ou un aveu (« c'est quoi un sophisme ? », « désolé pour l'argument d'autorité »)."""
    for m in rx.finditer(t):
        if config.negation is not None and config.negation.search(t[max(0, m.start() - 40): m.start()]):
            continue
        if not nominal:
            if config.exclusions is not None and config.exclusions.search(t[max(0, m.start() - 60): m.start()]):
                continue
            if config.exclusions_apres is not None and config.exclusions_apres.search(t[m.end(): m.end() + 30]):
                continue
        return m
    return None


def detecter(config: Config, texte: str, mention_du_bot: bool = False) -> Detection | None:
    """Mot code ou appel nominal dans un message ; None si le logicien doit se taire."""
    if not texte or texte.lstrip().startswith("!"):
        return None
    t, carte = A.normaliser_carte(texte)
    nominal = mention_du_bot or bool(config.appel and config.appel.search(t))
    if not nominal and len(texte) > config.limites["longueur_max_declencheur"]:
        return None
    for d in config.declencheurs:
        m = _premier_recevable(d.rx, t, config, nominal) if d.rx else None
        if m:
            indice = re.sub(r"\s+", " ", texte[carte[m.start()]: carte[m.end() - 1] + 1]).strip()
            return Detection(declencheur=d, indice=indice, nominal=nominal)
    if nominal:
        return Detection(declencheur=None, indice="logicien", nominal=True)
    return None


CODES_ACOTE_FAIBLES = {"aucun_terme", "contre_question"}


def est_vide(code: str, source_question: bool = False) -> bool:
    """L'analyse n'a rien relevé : en intervention spontanée, mieux vaut se taire que publier du bruit.
    Réponse à côté : l'absence de terme commun ne compte que si le message de départ est une question
    (calibrage sur l'archive : sinon, c'est presque toujours une réplique brève sans rapport avec le grief)."""
    if code in ("procede:rien", "analogie:rien", "acote:rien", "acote:source_introuvable", "acote:contre_question",
                "tendance:source_introuvable", "sujet:aucun") or code.endswith(":erreur"):
        return True
    if code.startswith("tendance:") and ("nature=aucune" in code or "diagnostic=sans_objet" in code or "diagnostic=pas_de_cas" in code):
        return True
    if code.startswith("sujet:") and ("mesure=" in code or "derive=non" in code):
        return True
    if code.startswith("acote:"):
        codes = set(code.split(":", 1)[1].split(","))
        if codes <= CODES_ACOTE_FAIBLES and not (source_question and "aucun_terme" in codes):
            return True
    return False


def entete(detection: Detection, auteur_cible: str) -> str:
    """Première ligne d'une intervention spontanée : ce qui l'a déclenchée, et comment la faire taire."""
    if detection.nominal:
        return f"-# Le logicien, interpellé, examine le message de {auteur_cible}."
    return (f"-# Intervention spontanée : « {A.extrait(detection.indice, 40)} » a été écrit ; le logicien examine le message de "
            f"{auteur_cible}. Un modérateur peut le faire taire ici avec `!logicien pause`.")


def demande_de_precision(detection: Detection, auteur_cible: str, catalogue: list[dict]) -> tuple[str, str]:
    """Mot code générique (« sophisme ») sans marqueur repéré : le logicien demande lequel."""
    texte = "\n".join([
        f"**« {A.extrait(detection.indice, 40)} » : lequel ?** Le logicien ne repère, dans le message de {auteur_cible}, "
        "aucun marqueur des procédés qu'il connaît. Il ne tranche donc pas.",
        "Qui avance qu'un raisonnement est fallacieux soutient un point de vue, qu'il doit pouvoir défendre : "
        "quel procédé, et à quel endroit du message ? Le nommer permet d'en discuter (répondre au message avec `!procede <nom>`).",
        "Procédés connus : " + ", ".join(f"`{s['id']}`" for s in catalogue) + ".",
        "-# F. H. van Eemeren et R. Grootendorst, *A Systematic Theory of Argumentation*, Cambridge University Press, 2004 "
        "(règle 2 : obligation de défendre).",
        A.PIED_RETOUR,
    ])
    return A.borner(texte), "precision:" + detection.id


def liste_mots(config: Config) -> str:
    """Réponse à « !logicien mots » : les mots codes et les règles d'intervention, en clair."""
    L = config.limites
    lignes = ["**Mots codes du logicien.** Quand l'un d'eux est écrit en réponse à un message (fonction *Répondre*), "
              "le logicien examine de lui-même le message visé et pose les questions critiques du procédé invoqué :"]
    lignes += [f"• {d.libelle}" for d in config.declencheurs]
    lignes.append(f"On peut aussi l'interpeller : « Logicien, … » en réponse à un message, ou en le mentionnant.")
    lignes.append(f"-# Limites : une intervention spontanée toutes les {L['delai_salon_secondes'] // 60} min au plus par salon, "
                  f"{L['par_heure']} par heure et {L['par_jour']} par jour sur tout le serveur ; jamais deux fois sur le même message ; "
                  "silence s'il ne relève rien. Les modérateurs peuvent le faire taire dans un salon : `!logicien pause [heures]`, "
                  "puis `!logicien reprise`." + ("" if config.actif else " **Interventions spontanées actuellement désactivées.**"))
    return A.borner("\n".join(lignes))
