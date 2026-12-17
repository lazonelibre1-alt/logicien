"""Moteur d'analyse du logicien : règles et motifs lexicaux, sans modèle de langage ni dépendance.

Paradigme : pragma-dialectique et théorie des schémas argumentatifs (Walton, Reed et Macagno, 2008).
Le moteur ne rend pas de verdict sur un sophisme informel : il relève des indices (motifs) et
pose la question critique correspondante. Chaque analyse rend (texte, code) : le texte est publié
sur Discord, le code (court, stable) sert au journal et aux tests de non-régression.

Toutes les fonctions sont pures : elles ne lisent que les textes reçus.
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

DOSSIER = Path(__file__).resolve().parent
LIMITE_DISCORD = 2000
PIED_RETOUR = "-# Votre avis aide à corriger le logicien : 👍 juste · 👎 à côté · 🤔 discutable."

# ---------------------------------------------------------------------------------------------
# Normalisation, mots vides, racinisation légère
# ---------------------------------------------------------------------------------------------

def sans_accents(texte: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texte) if unicodedata.category(c) != "Mn")


_URL = re.compile(r"https?://\S+")
_MENTION = re.compile(r"<(@[!&]?|#)\d+>|<a?:\w+:\d+>")
_CODE = re.compile(r"```.*?```", re.S)


def normaliser_carte(texte: str) -> tuple[str, list[int]]:
    """Comme normaliser, avec pour chaque caractère du résultat sa position dans le texte d'origine
    (pour citer l'indice tel que l'auteur l'a écrit, accents compris)."""
    brut = texte or ""
    for rx in (_CODE, _URL, _MENTION):  # effacés à longueur constante
        brut = rx.sub(lambda m: " " * len(m.group(0)), brut)
    sortie, carte, blanc = [], [], True
    for i, c in enumerate(brut):
        if c in "’ʼ`":
            c = "'"
        elif c in "«»":
            c = " "
        r = sans_accents(c.lower()).replace("œ", "oe").replace("æ", "ae")
        if not r:
            continue
        if r.isspace():
            if blanc:
                continue
            r, blanc = " ", True
        else:
            blanc = False
        for x in r:
            sortie.append(x)
            carte.append(i)
    while sortie and sortie[-1] == " ":
        sortie.pop(); carte.pop()
    return "".join(sortie), carte


def normaliser(texte: str) -> str:
    """Minuscules, sans accents, apostrophes droites, sans liens ni mentions : texte où cherchent les motifs."""
    return normaliser_carte(texte)[0]


MOTS_VIDES = set("""
a ai aie aient aies ait alors as au aucun aucune aupres auquel aura aurai auraient aurais aurait auras aurez auriez
aurions aurons auront aussi autre autres aux auxquelles auxquels avaient avais avait avant avec avez aviez avions avoir
avons ayant ayez ayons bah bcp ben beaucoup bien bon bref c ca car ce ceci cela celle celles celui cependant certain
certaine certaines certains ces cet cette ceux chaque chez ci comme comment contre d dans de des deja depuis dès des
deux devant doit doivent donc dont du duquel e eh elle elles en encore entre es est et etaient etais etait etant ete
etes etiez etions etre eu eue eues eument eurent eus eusse eut eux faire fais fait faites faut fois font fut genre
ha hein hors i ici il ils j je jusqu jusque l la laquelle le lequel les lesquelles lesquels leur leurs lol lui m ma
mais mdr me meme memes mes moi moins mon n ne ni non nos notre nous o on ont ou ouais oui par parce pas peu peut
peuvent plus plutot pour pourquoi pourrait pouvoir ptdr puis puisque qu quand que quel quelle quelles quels qui quoi
s sa sans se sera serai seraient serais serait seras serez seriez serions serons seront ses si sien soi soit sommes son
sont sous suis sur t ta te tes toi ton toujours tous tout toute toutes tres trop tu un une unes uns vers via voila vont
vos votre vous vu y oh ok okay xd ptn bref truc trucs chose choses gens dit dire dis disent faites peux veux veut
voir vois voit avez sais sait savoir crois croit pense penses pensez parle parler parles moment fois rien quelque
quelques tellement vraiment juste deja jamais aujourd hui autant ainsi selon cas certes donc enfin etc
""".split())


def raciner(mot: str) -> str:
    """Racinisation légère du français (suppression du pluriel et de quelques suffixes),
    dans l'esprit de J. Savoy, « A stemming procedure and stopword list for general French
    corpora », JASIS 50(10), 1999. Volontairement prudente : elle sert à mesurer des
    recouvrements lexicaux, pas à analyser la morphologie."""
    m = mot
    if len(m) > 5 and m.endswith("aux"):
        m = m[:-3] + "al"
    elif len(m) > 3 and m[-1] in "sx":
        m = m[:-1]
    for suffixe in ("issement", "ements", "ement", "ations", "ation", "atrice", "ateur", "iques", "ique", "ismes",
                    "isme", "istes", "iste", "ites", "ite", "euses", "euse", "eurs", "eur", "ives", "ive", "ies",
                    "ie", "ifs", "if", "ees", "ee", "er", "ez", "es", "e"):
        if m.endswith(suffixe) and len(m) - len(suffixe) >= 4:
            return m[: -len(suffixe)]
    return m


def mots(texte: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", normaliser(texte))


def termes(texte: str) -> dict[str, str]:
    """Mots pleins du texte : racine -> première forme rencontrée."""
    res: dict[str, str] = {}
    for m in mots(texte):
        if len(m) < 3 or m in MOTS_VIDES or m.isdigit():
            continue
        res.setdefault(raciner(m), m)
    return res


def extrait(texte: str, n: int = 220) -> str:
    t = re.sub(r"\s+", " ", (texte or "").replace("`", "'")).strip()
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def citer(etiquette: str, auteur: str, texte: str, n: int = 220) -> str:
    return f"> {etiquette} ({auteur}) : « {extrait(texte, n)} »"


def borner(texte: str) -> str:
    """Discord refuse plus de 2 000 caractères : coupe proprement à la ligne."""
    if len(texte) <= LIMITE_DISCORD:
        return texte
    lignes, total = [], 0
    for ligne in texte.split("\n"):
        if total + len(ligne) + 1 > LIMITE_DISCORD - 2:
            break
        lignes.append(ligne)
        total += len(ligne) + 1
    return "\n".join(lignes) + "\n…"


# ---------------------------------------------------------------------------------------------
# Motifs (sur texte normalisé : minuscules, sans accents)
# ---------------------------------------------------------------------------------------------

def _rx(*motifs: str) -> re.Pattern:
    return re.compile("|".join(f"(?:{m})" for m in motifs))


def chercher(rx: re.Pattern, t: str, origine: str | None = None, carte: list[int] | None = None) -> str | None:
    """Premier passage reconnu ; rendu tel qu'écrit dans le texte d'origine si la carte est fournie."""
    m = rx.search(t)
    if not m:
        return None
    if origine is not None and carte:
        return re.sub(r"\s+", " ", origine[carte[m.start()]: carte[m.end() - 1] + 1]).strip()
    return m.group(0).strip()


# Actes de la question (n'est retenu que ce qui est explicitement marqué)
Q_NORME = _rx(r"\b(faut|faudrait|faudra)[- ]il\b", r"\b(doit|devrait|devra)[- ](on|il|elle|ils|elles)\b",
              r"\b(doivent|devraient)[- ](ils|elles)\b", r"\b(devons|devrions)[- ]nous\b",
              r"\best[- ]ce (que c'est |)(bien|mal|normal|juste|injuste|legitime|acceptable|moral|immoral|souhaitable)\b",
              r"\b(a[- ]t[- ]on|avons[- ]nous|ont[- ](ils|elles)|a[- ]t[- ](il|elle)) le droit\b",
              r"\bpour ou contre\b", r"\b(est[- ]il|est[- ]ce|c'est) (legitime|souhaitable|acceptable|moral|immoral|juste|injuste|normal)\b")
Q_CAUSE = _rx(r"(?<!c'est )\bpourquoi\b(?! pas\b)", r"\bcomment (ca|cela) se fait\b", r"\bcomment se fait[- ]il\b",
              r"\bqu'est[- ]ce qui (explique|cause|provoque|fait que)\b", r"\b(a cause|en raison) de quoi\b",
              r"\bquelles? (est|sont) (la|les) causes?\b", r"\bd'ou (vient|viennent|provient)\b")
Q_DEFINITION = _rx(r"\bc'est quoi (un|une|des) [a-z'-]+( [a-z'-]+)?\s*\?",
                   r"\bqu'est[- ]ce (que|qu') ?(c'est (que |qu')?)?(un|une|le|la|les|l') ?[a-z'-]+( [a-z'-]+){0,2}\s*\?",
                   r"\bque (signifie|veut dire|designe)\b", r"\b(ca|cela) veut dire quoi\b", r"\bdefinition\b",
                   r"\bdefini(r|s|t|ssez|ssons)\b", r"\bqu'entend(s|ez)?[- ](tu|vous|on) par\b", r"\bc'est quoi (la definition|le sens)\b")
Q_FAIT = _rx(r"\bcombien\b", r"\b(est[- ]il|est[- ]ce|c'est) vrai\b", r"\by a[- ]t[- ]il\b", r"\bexiste[- ]t[- ](il|elle)\b",
             r"\bquel(le)?s? (est|sont|etait|etaient) (le|la|les) (taux|nombre|chiffres?|pourcentage|part|proportion|montant|date)\b",
             r"\b(as[- ]tu|avez[- ]vous|a[- ]t[- ]on) (des|une|un) (chiffres?|donnees|sources?|etudes?|preuves?)\b",
             r"\bquand (est|a|ont|sont|etait|aura)\b", r"\bsource\s*\?")
Q_ADRESSEE = _rx(r"\b(tu|vous) (en )?(penses|pensez|crois|croyez|ferais|feriez|fais|faites|votes|votez|voterais|voteriez|preferes|preferez|choisirais|choisiriez)\b",
                 r"\b(penses|pensez|crois|croyez|ferais|feriez|votes|votez|preferes|preferez)[- ](tu|vous)\b", r"\b(ton|votre) avis\b", r"\btoi,? (tu|t')")

# Indices dans la réponse
R_NORME = _rx(r"\bil (faut|faudrait|faudra)\b", r"\bon (doit|devrait|devra|ne doit|ne devrait)\b",
              r"\b(doivent|devraient|devrait)\b",
              r"\bc'est (bien|mal|normal|anormal|juste|injuste|scandaleux|honteux|inadmissible|inacceptable|degueulasse|indecent|immoral|grave|legitime)\b",
              r"\b(scandale|honte|honteux|honteuse|inadmissible|inacceptable|intolerable|indigne|legitime|illegitime|souhaitable|immoral|injuste)\b",
              r"\b(je suis|on est|suis) (pour|contre)\b", r"\bmeritent?\b")
R_FAIT = _rx(r"\d+([.,]\d+)?\s*(%|pour ?cents?|millions?|milliards?|euros?|€|\$|ans|annees|fois|morts|cas|personnes)\b",
             r"(?<!\d)(19|20)\d\d(?!\d)",
             r"\b(etudes?|enquetes?|rapports?|donnees|chiffres|statistiques?|insee|ined|oms|eurostat|ocde|drees|dares|sources?|recensement|sondages?|historiquement)\b",
             r"\b(selon|d'apres) (le|la|les|l'|une?|des)\b")
R_CAUSE = _rx(r"\bparce qu", r"\bcar\b", r"\ba cause d", r"\ben raison d", r"\bdu fait d", r"\bpuisqu", r"\bgrace a\b",
              r"\b(c'est|est) du a\b", r"\bs'explique\b", r"\b(vient|viennent|provient) d", r"\b(explique|expliquent|provoque|provoquent|entraine|entrainent|cause|causent)\b")
R_DEFINITION = _rx(r"\bc'est[- ]a[- ]dire\b", r"\b(signifie|designe|designent)\b", r"\bse definit\b", r"\bpar definition\b",
                   r"\bdefinition\b", r"\bon appelle\b", r"\bveut dire\b", r"\bau sens (de|ou|du)\b")
R_EXEMPLE = _rx(r"\bpar exemple\b", r"\bexemple\b", r"\bgenre (quand|comme)\b", r"\bcomme (quand|lorsque)\b")
R_DIRECTE = _rx(r"^(oui|non|si|ouais|ouai|nan|absolument|evidemment|bien sur|pas du tout|certainement|exactement|effectivement|tout a fait|jamais|carrement|clairement|pas vraiment|bien entendu|pas beaucoup|peu|beaucoup|aucun|aucune|plein|ca depend|cela depend|depend|aucune idee|je ne sais pas|je sais pas|j'en sais rien)\b",
                r"\bje (ne )?(pense|crois) (que oui|que non|pas)\b", r"\bla reponse (est|c'est)\b")
R_AD_HOMINEM = _rx(
    r"\b(t'es|tu es|t'est|vous etes|t es) ((un|une|qu'un|qu'une|vraiment|bien|trop|juste|encore|completement|totalement|gros|grosse|sale|pauvre) ){0,3}(con|conne|idiot|idiote|debile|abruti|abrutie|imbecile|cretin|cretine|stupide|ignorant|ignorante|inculte|naif|naive|facho|gauchiste|bobo|troll|complotiste|mytho|clown|guignol|bouffon|teubé|teube|demeure)\b",
    r"\bvenant de (toi|vous|lui|quelqu'un comme)\b", r"\btu dis (ca|cela) parce que (tu|t')\b",
    r"\bretourne a l'ecole\b", r"\bva (lire|te renseigner|apprendre)\b", r"\bavec ton (niveau|bac|qi)\b")
R_DETOURNEMENT = _rx(r"\bet (les|la|le|l'|ces|ceux|celles|les autres)\b[^.?!\n]{0,60}\balors\s*\?",
                     r"\bet (toi|vous),? alors\s*\?", r"\bpourquoi (tu|vous|on) (ne )?(parles?|parlez|dis|dites) (pas|jamais|rien) (de|des|du|sur)\b",
                     r"\bet pendant ce temps\b", r"\bon (ne )?parle (pas|jamais) de\b", r"\bet (les|la|le) [a-z' ]{2,40}, (tu|vous) en (penses|pensez|dis|dites) quoi\b")

# Proportions, généralités, universels, cas individuels
POURCENT = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:%|pour ?cents?)")
UN_SUR = re.compile(r"\b(\d+|un|une|deux|trois|quatre)\s+(?:\w+\s+)?sur\s+(\d+|deux|trois|quatre|cinq|six|dix|cent|mille)\b")
STATISTIQUE = _rx(r"\d+(?:[.,]\d+)?\s*(?:%|pour ?cents?)", r"\bde (plus|moins) en (plus|moins)\b", r"\b(la plupart|la majorite|une majorite|la minorite|une minorite|majoritairement|minoritairement)\b",
                  r"\ben moyenne\b", r"\b(mediane|moyenne)\b", r"\btendances?\b", r"\bstatistiquement\b", r"\bstatistiques?\b",
                  r"\bprobabilites?\b", r"\b(plus|moins) (souvent|frequemment|probablement|susceptibles?|de chances?)\b",
                  r"\b\d+(?:[.,]\d+)? fois plus\b", r"\b(taux|proportion|frequence|prevalence|incidence|risque accru|surrepresent\w*|sous[- ]represent\w*)\b",
                  r"\b(generalement|en general|globalement|frequemment|souvent|rarement|en majorite)\b",
                  r"\b(beaucoup|nombre|une partie|bon nombre|une bonne partie) d", r"\bcorrel\w*\b", r"\b(etudes?|enquetes?) (montrent|montre|indiquent|indique|disent|dit)\b")
UNIVERSEL = _rx(r"\b(tous|toutes) (les|ces|ses|leurs|nos|vos|des)\b", r"\btout le monde\b", r"\bchaque\b",
                r"\b(aucun|aucune|nul) (ne |n'|[a-z]+ (ne |n'))", r"\bpersonne (ne|n')\b", r"\bsans exception\b",
                r"\b(les|des) [a-z]{3,}s (ne |n')?[a-z]{2,} (toujours|jamais)\b", r"\b(ils|elles) (sont|ont|font) (toujours|jamais)\b",
                r"\bsystematiquement\b", r"\b100\s*(%|pour ?cent)", r"\bn'importe (quel|quelle|qui)\b", r"\bils sont tous\b", r"\btous pareils?\b", r"\btous les memes\b")
GENERIQUE = _rx(r"\b(les|des) [a-z]{3,}s (sont|ont|font|vont|veulent|pensent|aiment|votent|croient|savent|peuvent|restent|deviennent)\b",
                r"\bles (gens|hommes|femmes|jeunes|vieux|riches|pauvres|francais|etrangers|immigres|musulmans|chretiens|juifs|athees|noirs|blancs|arabes|americains|russes|chinois|profs|medecins|flics|policiers|patrons|politiques|chomeurs|fonctionnaires|ecolos|gauchistes|fachos)\b",
                r"\b(un|une) [a-z]{3,}, (ca|c'est|il|elle) (est|a|fait|veut)\b")
ANECDOTE = _rx(r"\bj'en connais\b", r"\bje connais (quelqu'un|des gens|des personnes|des [a-z]+s qui|un|une|plein|pas mal|beaucoup|personnellement|perso)\b",
               r"\bmoi,? (je |j')(ne |n')?(connais|fais|vis|travaille|gagne|mange|bois|fume|paie|paye|vote|votais|habite)\b",
               r"\b(mon|ma|mes) (pere|mere|parents?|frere|soeur|cousin|cousine|cousins|oncle|tante|voisin|voisine|voisins|ami|amie|amis|pote|potes|copain|copine|collegue|collegues|grand[- ]pere|grand[- ]mere|grands[- ]parents|fils|fille|enfants?|patron|beau[- ]frere|belle[- ]soeur|mari|femme|entourage|famille),? (est|a|n'|ne |fait|vit|travaille|gagne|vote|votait|etait|avait|qui|il |elle |ils |elles |aussi|lui|par exemple)",
               r"\bdans mon (entourage|quartier|village|travail|boulot|cas)\b", r"\bautour de moi\b",
               r"\b(un|une) (ami|amie|pote|collegue|connaissance|voisin|voisine|cousin|cousine) (a moi|de moi|qui)\b",
               r"\bj'ai (vu|connu|rencontre) (un|une|des|plein|pas mal|beaucoup) [^.?!\n]{1,40}\bqui\b", r"\bje suis (moi[- ]meme|la preuve)\b", r"\bla preuve,? (moi|mon|ma)\b")
CONCLUSION = _rx(r"\bdonc\b", r"\balors\b", r"\bla preuve\b", r"\bc'est bien que\b", r"\bbref\b", r"\bc'est pour ca que\b")
ANALOGIE = _rx(r"\bc'est (comme|pareil|la meme chose|exactement comme|un peu comme|comparable)\b", r"\bc'est comme si\b", r"\bcomme si\b",
               r"\bau meme titre que\b", r"\bde (la )?meme (maniere|facon) que\b", r"\bde meme que\b", r"\bautant dire\b",
               r"\b(ca|cela|ce qui) (reviendrait|revient|equivaut|equivaudrait) a\b", r"\btout comme\b", r"\ba l'image d", r"\bc'est le meme principe\b",
               r"\bpar analogie\b", r"\bcomparer\b", r"\bc'est un peu (le|la) [a-z]+ de\b")
DICHOTOMIE = _rx(r"\bsoit\b[^.?!\n]{2,120}\bsoit\b", r"\bou bien\b[^.?!\n]{2,120}\bou bien\b", r"\bou alors\b",
                 r"\bsi (tu |vous |t')(n'es|n'etes|n'est|es|etes|est) pas [^.?!\n]{1,40}?(alors |c'est que |)(tu |vous |t')(es|etes|est)\b",
                 r"\bavec (nous|moi) ou contre (nous|moi)\b", r"\bil n'y a que deux\b", r"\b(deux|2) (choix|options|possibilites|solutions)\b",
                 r"\bl'un ou l'autre\b", r"\bou c'est\b[^.?!\n]{2,80}\bou c'est\b", r"\bpas d'autres? (choix|options?|solutions?|alternatives?)\b",
                 r"\b(seule|unique) (option|solution|alternative|issue)\b", r"\bc'est (ca|cela) ou\b", r"\bou (tu|vous) (es|etes|est)\b[^.?!\n]{1,40}\bou (tu|vous) (es|etes|est)\b")


# ---------------------------------------------------------------------------------------------
# Classement d'un message
# ---------------------------------------------------------------------------------------------

@dataclass
class Profil:
    texte: str
    norm: str
    question: bool
    actes_q: dict = field(default_factory=dict)     # acte -> indice (question : explicitement marqué)
    indices: dict = field(default_factory=dict)     # catégorie -> indice


def est_question(texte: str) -> bool:
    t = normaliser(texte)
    return "?" in t or bool(re.match(r"^(pourquoi|comment|combien|quand|ou|qui|quel|quelle|quels|quelles|est[- ]ce|faut[- ]il|doit[- ]on|peut[- ]on|y a[- ]t[- ]il)\b", t))


def profiler(texte: str) -> Profil:
    t, carte = normaliser_carte(texte)
    p = Profil(texte=texte, norm=t, question=est_question(texte))
    for nom, rx in (("norme", Q_NORME), ("cause", Q_CAUSE), ("definition", Q_DEFINITION), ("fait", Q_FAIT)):
        i = chercher(rx, t, texte, carte)
        if i:
            p.actes_q[nom] = i
    brut = (texte or "")
    for nom, rx in (("norme", R_NORME), ("fait", R_FAIT), ("cause", R_CAUSE), ("definition", R_DEFINITION),
                    ("exemple", R_EXEMPLE), ("directe", R_DIRECTE), ("ad_hominem", R_AD_HOMINEM),
                    ("detournement", R_DETOURNEMENT), ("statistique", STATISTIQUE), ("universel", UNIVERSEL),
                    ("generique", GENERIQUE), ("anecdote", ANECDOTE), ("adressee", Q_ADRESSEE),
                    ("analogie", ANALOGIE), ("dichotomie", DICHOTOMIE), ("conclusion", CONCLUSION)):
        i = chercher(rx, t, texte, carte)
        if i:
            p.indices[nom] = i
    if "fait" not in p.indices and _URL.search(brut):
        p.indices["fait"] = "lien vers une source"
    return p


def acte_principal(p: Profil) -> str | None:
    """Acte explicitement marqué d'une question, ou d'une thèse affirmative."""
    if p.question:
        for nom in ("definition", "cause", "norme", "fait"):
            if nom in p.actes_q:
                return nom
        return None
    if "norme" in p.indices:
        return "norme"
    if "fait" in p.indices:
        return "fait"
    if "cause" in p.indices:
        return "cause"
    return None


def niveau(p: Profil) -> str | None:
    if "statistique" in p.indices or "generique" in p.indices or ("universel" in p.indices and "anecdote" not in p.indices):
        return "general"
    if "anecdote" in p.indices:
        return "personnel"
    return None


# ---------------------------------------------------------------------------------------------
# 1. Réponse à côté
# ---------------------------------------------------------------------------------------------

def analyser_a_cote(question: str, reponse: str, auteur_q: str = "?", auteur_r: str = "?") -> tuple[str, str]:
    q, r = profiler(question), profiler(reponse)
    aq, nq, nr = acte_principal(q), niveau(q), niveau(r)
    constats, questions, codes = [], [], []
    depart, e = ("La question", "e") if q.question else ("Le message de départ", "")

    # Acte demandé / acte accompli
    if aq == "norme" and "fait" in r.indices and "norme" not in r.indices:
        codes.append("norme>fait")
        constats.append(f"{depart} est normati{'ve' if e else 'f'} (« {q.actes_q.get('norme') or q.indices.get('norme')} ») ; la réponse apporte des faits (« {r.indices['fait']} ») sans conclure sur la norme.")
        questions.append("Quelle conclusion sur ce qu'il faut faire la réponse tire-t-elle de ces faits, et par quelle prémisse de valeur ? Un constat ne suffit pas seul à fonder un devoir (Hume, *Traité de la nature humaine*, III, 1, 1).")
    elif aq == "fait" and "norme" in r.indices and "fait" not in r.indices and "directe" not in r.indices:
        codes.append("fait>norme")
        constats.append(f"{depart} est factuel{'le' if e else ''} (« {q.actes_q.get('fait') or q.indices.get('fait')} ») ; la réponse porte un jugement de valeur (« {r.indices['norme']} ») sans fait ni source.")
        questions.append("Ce jugement répond-il à la question de fait ? Quel constat, quelle donnée y répondrait ?")
    elif aq == "cause" and "cause" not in r.indices and "norme" in r.indices:
        codes.append("cause>norme")
        constats.append(f"{depart} demande une cause (« {q.actes_q['cause']} ») ; la réponse évalue (« {r.indices['norme']} ») sans avancer d'explication.")
        questions.append("Quelle cause la réponse propose-t-elle ? Juger un phénomène n'explique pas pourquoi il se produit.")
    elif aq == "definition" and ("anecdote" in r.indices or "exemple" in r.indices) and "definition" not in r.indices:
        codes.append("definition>exemple")
        constats.append(f"{depart} demande une définition ; la réponse donne un exemple ou un cas, sans définir.")
        questions.append("Quel est le critère qui fait que l'exemple tombe sous le terme ? Un exemple illustre une définition, il ne la remplace pas.")

    # Niveau de généralité
    if nq == "general" and nr == "personnel" and "statistique" not in r.indices:
        codes.append("general>personnel")
        constats.append(f"Le message de départ parle d'une tendance ou d'un ensemble (« {q.indices.get('statistique') or q.indices.get('generique') or q.indices.get('universel')} ») ; la réponse invoque un cas personnel (« {r.indices['anecdote']} »).")
        questions.append("Le cas cité contredit-il vraiment l'énoncé général, ou en est-il une exception attendue ? (voir aussi « Contre-exemple ou tendance ? »)")
    elif q.question and "adressee" in q.indices and nq is None and nr == "general" and not re.search(r"\b(je|j'|moi|me|m'|mon|ma|mes)\b", r.norm):
        codes.append("personnel>general")
        constats.append("La question s'adresse à la personne (« tu », « vous ») ; la réponse parle des gens en général, sans dire ce qu'elle pense ou fait elle-même.")
        questions.append("Quelle est la position de la personne interrogée elle-même ?")

    # Déplacements vers la personne ou vers un autre cas
    if "ad_hominem" in r.indices:
        codes.append("personne")
        constats.append(f"La réponse vise la personne (« {r.indices['ad_hominem']} ») plutôt que la question.")
        questions.append("Si l'on retire ce qui concerne la personne, que reste-t-il comme réponse à la question ?")
    if "detournement" in r.indices:
        codes.append("autre_cas")
        constats.append(f"La réponse oppose un autre cas (« {r.indices['detournement']} ») au lieu de traiter celui qui est posé.")
        questions.append("L'autre cas, même avéré, change-t-il la réponse à la question posée ? Les deux questions peuvent être traitées séparément.")
    contre_question = r.question and "directe" not in r.indices and not any(k in r.indices for k in ("fait", "cause", "definition", "norme"))
    if q.question and contre_question:
        codes.append("contre_question")
        constats.append("La réponse est elle-même une question : demande de précision, ou esquive ?")

    # Recouvrement lexical
    tq, tr = termes(question), termes(reponse)
    communs = [tq[k] for k in tq if k in tr]
    if len(tq) >= 3 and not communs:
        codes.append("aucun_terme")
        constats.append(f"Aucun mot plein du message de départ ne revient dans la réponse (0 sur {len(tq)}) : changement de sujet, ou simple reformulation ?")
    elif len(tq) >= 3:
        constats.append(f"Termes communs : {len(communs)} sur {len(tq)} ({', '.join(communs[:5])}).")
    if "directe" in r.indices:
        constats.append(f"La réponse commence par une prise de position directe (« {r.indices['directe']} »).")

    tete = ("**Réponse à côté ?** " + ("Quelqu'un a posé la question suivante ; quelqu'un d'autre y a répondu."
                                        if q.question else "Quelqu'un a écrit ceci ; quelqu'un d'autre y a répondu.")
            + " Indices relevés par motifs, à discuter, pas un verdict.")
    corps = [tete, citer("Question" if q.question else "Message", auteur_q, question), citer("Réponse", auteur_r, reponse)]
    actes_r = [n for n in ("norme", "fait", "cause", "definition") if n in r.indices] + (["cas"] if "anecdote" in r.indices else [])
    decalage = [c for c in codes if c not in ("aucun_terme", "contre_question")]
    corps.append(f"Transcription : Q = `{aq or '?'}`, R = `{' ∧ '.join(actes_r) or '?'}` ⇒ "
                 + ("`Q ≠ R`" if decalage else "`Q ≟ R`") + ".")
    if not codes:
        corps.append("• Aucun décalage repéré par les motifs (acte demandé, niveau de généralité, déplacement). Cela ne garantit pas que la réponse soit pertinente.")
    corps += [f"• {c}" for c in constats]
    if questions:
        corps.append("**À examiner :** " + " ".join(questions[:2]))
    if q.question:
        corps.append(f"**Pour tous :** la réponse de {auteur_r} dit-elle oui, non, ou parle-t-elle d'autre chose ?")
    else:
        corps.append(f"**Pour tous :** la réponse de {auteur_r} approuve-t-elle, conteste-t-elle, ou parle-t-elle d'autre chose ?")
    corps.append("-# Repères : question en discussion (C. Roberts, *Semantics & Pragmatics* 5, 2012) ; maxime de relation (H. P. Grice, « Logic and Conversation », 1975).")
    corps.append(PIED_RETOUR)
    code = "acote:" + (",".join(codes) if codes else "rien")
    return borner("\n".join(corps)), code


# ---------------------------------------------------------------------------------------------
# 2. Contre-exemple ou tendance (∃ / ∀)
# ---------------------------------------------------------------------------------------------

_NOMBRES = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "dix": 10, "cent": 100, "mille": 1000}


def proportion(texte: str) -> float | None:
    t = normaliser(texte)
    m = POURCENT.search(t)
    if m:
        v = float(m.group(1).replace(",", "."))
        return v if 0 < v <= 100 else None
    m = UN_SUR.search(t)
    if m:
        a = _NOMBRES.get(m.group(1)) or (int(m.group(1)) if m.group(1).isdigit() else None)
        b = _NOMBRES.get(m.group(2)) or (int(m.group(2)) if m.group(2).isdigit() else None)
        if a and b and 0 < a < b:
            return round(100 * a / b, 1)
    return None


def nature_enonce(p: Profil, texte: str) -> str | None:
    """statistique, universel, generique ou None. Un pourcentage inférieur à 100 l'emporte sur « tous »."""
    v = proportion(texte)
    if v is not None and v < 100:
        return "statistique"
    if "universel" in p.indices and "statistique" not in p.indices:
        return "universel"
    if "statistique" in p.indices:
        return "statistique"
    if "universel" in p.indices:
        return "universel"
    if "generique" in p.indices:
        return "generique"
    return None


def _fmt(v: float) -> str:
    return (f"{v:.1f}".rstrip("0").rstrip(".")).replace(".", ",")


def analyser_tendance(enonce: str, objection: str | None, auteur_e: str = "?", auteur_o: str = "?") -> tuple[str, str]:
    """objection None : l'analyse porte sur l'énoncé seul (demandée sur l'énoncé, sans objection retrouvée)."""
    seul = objection is None
    e, o = profiler(enonce), profiler(objection or "")
    nature = nature_enonce(e, enonce)
    cas = o.indices.get("anecdote")
    corps = ["**Contre-exemple ou tendance ?**", citer("Énoncé", auteur_e, enonce)]
    if seul:
        corps.append("-# Analyse de l'énoncé seul ; pour confronter une objection, demandez l'analyse sur l'objection.")
    else:
        corps.append(citer("Objection", auteur_o, objection))
    codes = [f"nature={nature or 'aucune'}", "cas=sans_objection" if seul else f"cas={'oui' if cas else 'non'}"]
    v0 = proportion(enonce)
    forme = {"statistique": f"Fréq(P) = {_fmt(v0)} %" if v0 is not None and v0 < 100 else "Fréq(P) élevée",
             "universel": "∀x P(x)", "generique": "Gén x P(x)"}.get(nature)
    if forme:
        ligne = f"Transcription : énoncé `{forme}`"
        if not seul and cas:
            ligne += " ; objection `∃x ¬P(x)` ⇒ " + ("`¬∀x P(x)` : réfutation, si le cas est avéré." if nature == "universel"
                                                    else "compatible avec l'énoncé : pas de réfutation." if nature == "statistique"
                                                    else "tout dépend de la lecture : tous, ou la plupart ?")
        corps.append(ligne + ("" if ligne.endswith(".") or ligne.endswith("?") else "."))

    if nature == "statistique":
        v = proportion(enonce)
        indice = e.indices.get("statistique") or (f"{_fmt(v)} %" if v else "")
        corps.append(f"L'énoncé est **statistique** (« {indice} ») : il décrit une fréquence ou une tendance, non une règle sans exception.")
        if v is not None and v < 100:
            corps.append(f"Si {_fmt(v)} % sont concernés, {_fmt(100 - v)} % ne le sont pas : rencontrer quelqu'un qui fait exception est exactement ce que l'énoncé prévoit.")
        elif re.search(r"\b(plus|moins)\b.*\bque\b|\bfois plus\b|\ben moyenne\b", e.norm):
            corps.append("Une différence de moyenne ou de fréquence entre groupes laisse de nombreux individus faire exception : les distributions se chevauchent.")
        else:
            corps.append("Une tendance admet des exceptions par définition : un cas contraire ne la contredit pas.")
        if seul:
            corps.append("En logique, un cas ne réfute qu'un énoncé universel (« pour tout x », ∀) ; il ne dit rien d'une proportion.")
            codes.append("diagnostic=enonce_seul")
        elif cas:
            corps.append(f"L'objection oppose un cas individuel (« {cas} ») : en logique, un cas ne réfute qu'un énoncé universel (« pour tout x », ∀) ; il ne dit rien d'une proportion. C'est aussi ignorer le taux de base.")
            codes.append("diagnostic=cas_contre_tendance")
        else:
            corps.append("Je ne repère pas de cas individuel dans l'objection ; si elle conteste la mesure elle-même, c'est le bon terrain.")
            codes.append("diagnostic=pas_de_cas")
        corps.append("**Ce qui pourrait contester l'énoncé :** une autre mesure sur un échantillon représentatif, ou une critique de la source, de la définition ou de la méthode.")
        corps.append("-# A. Tversky et D. Kahneman, « Belief in the law of small numbers », *Psychological Bulletin* 76(2), 1971.")
    elif nature == "universel":
        corps.append(f"L'énoncé est **universel** (« {e.indices['universel']} ») : il ne souffre aucune exception.")
        if seul:
            corps.append("Un seul contre-exemple vérifié suffit à le réfuter (non-∀x P(x) équivaut à ∃x non-P(x)).")
            codes.append("diagnostic=enonce_seul")
        elif cas:
            corps.append(f"L'objection avance un cas (« {cas} ») : un seul contre-exemple suffit à réfuter un énoncé universel (non-∀x P(x) équivaut à ∃x non-P(x)). L'objection est **recevable en logique**.")
            codes.append("diagnostic=contre_exemple_recevable")
        else:
            corps.append("Je ne repère pas de cas individuel dans l'objection. Un seul contre-exemple vérifié suffirait à réfuter l'énoncé.")
            codes.append("diagnostic=pas_de_cas")
        corps.append("**À vérifier :** le cas avancé en est-il vraiment un ? L'auteur voulait-il dire « tous » ou seulement « la plupart » ? S'il s'agit de « la plupart », un cas ne suffit plus.")
    elif nature == "generique":
        corps.append(f"L'énoncé est **générique** (« {e.indices['generique']} ») : en français, ces phrases admettent couramment des exceptions (« les oiseaux volent » reste vrai malgré les manchots).")
        if seul:
            codes.append("diagnostic=enonce_seul")
        elif cas:
            corps.append(f"L'objection oppose un cas (« {cas} »). Avant de conclure, il faut savoir ce que l'énoncé affirme.")
            codes.append("diagnostic=generique_ambigu")
        else:
            codes.append("diagnostic=pas_de_cas")
        corps.append(f"**Question à {auteur_e} :** voulez-vous dire tous, la plupart, ou plus souvent que d'autres ? Seul « tous » est réfuté par un cas.")
        corps.append("-# S.-J. Leslie, « Generics: Cognition and Acquisition », *Philosophical Review* 117(1), 2008.")
    else:
        corps.append("Je ne repère ni proportion, ni généralité, ni « tous » dans l'énoncé cité : la distinction entre tendance (∃, « la plupart ») et règle universelle (∀) ne s'applique peut-être pas ici.")
        codes.append("diagnostic=sans_objet")

    # Symétrique : généralisation tirée d'un seul cas
    if "anecdote" in o.indices and ("universel" in o.indices or "generique" in o.indices) and "conclusion" in o.indices:
        corps.append(f"**Attention, en sens inverse :** l'objection semble tirer une généralité (« {o.indices.get('universel') or o.indices.get('generique')} ») d'un cas personnel : un cas ne fonde pas plus une règle qu'il ne réfute une tendance.")
        codes.append("generalisation_hative")
    corps.append(PIED_RETOUR)
    return borner("\n".join(corps)), "tendance:" + ",".join(codes)


# ---------------------------------------------------------------------------------------------
# 3. Dérive du sujet
# ---------------------------------------------------------------------------------------------

def analyser_sujet(sujet: str, recents: list[str], origine: str, cible: str | None = None, auteur_cible: str = "?") -> tuple[str, str]:
    """sujet : question de départ ; recents : textes des derniers messages (hors bots) ; origine : d'où vient le sujet."""
    ts = termes(sujet)
    corps = ["**Rappel du sujet**", f"> Question de départ ({origine}) : « {extrait(sujet, 300)} »"]
    codes = []
    retenus = [m for m in recents if len(termes(m)) >= 2]
    if len(ts) < 1:
        corps.append("Le sujet ne contient pas assez de mots pleins pour mesurer la dérive.")
        codes.append("mesure=impossible")
    elif len(retenus) < 5:
        corps.append("Trop peu de messages récents pour mesurer la dérive.")
        codes.append("mesure=trop_peu")
    else:
        sur = sum(1 for m in retenus if set(termes(m)) & set(ts))
        part = round(100 * sur / len(retenus))
        compte, forme = Counter(), {}
        for m in retenus:
            for k, v in termes(m).items():
                if k not in ts:
                    compte[k] += 1
                    forme.setdefault(k, Counter())[v] += 1
        nouveaux = [forme[k].most_common(1)[0][0] for k, n in compte.most_common(12) if n >= 3][:5]
        corps.append(f"Sur les {len(retenus)} derniers messages, {sur} ({part} %) reprennent au moins un terme de la question de départ.")
        if nouveaux:
            corps.append(f"Termes nouveaux les plus fréquents : {', '.join(nouveaux)}.")
        corps.append(f"Transcription : `part(Q₀) = {part} %`.")
        if part < 40:
            corps.append("Le fil semble s'être éloigné de la question de départ. Y revenir, ou ouvrir un fil distinct pour le sujet secondaire ?")
            codes.append("derive=oui")
        else:
            corps.append("Le fil reste majoritairement lié à la question de départ.")
            codes.append("derive=non")
        codes.append(f"part={part}")
    if cible is not None:
        communs = [ts[k] for k in termes(cible) if k in ts]
        if communs:
            corps.append(f"Le message de {auteur_cible} partage {len(communs)} terme(s) avec la question de départ ({', '.join(communs[:4])}).")
            codes.append("cible=liee")
        else:
            corps.append(f"Le message de {auteur_cible} ne reprend aucun terme de la question de départ : se rattache-t-il à elle, et comment ?")
            codes.append("cible=sans_lien")
    corps.append("-# Indicateur lexical (mots pleins communs) : il repère les changements de vocabulaire, non les changements de sens.")
    corps.append(PIED_RETOUR)
    return borner("\n".join(corps)), "sujet:" + ",".join(codes)


# ---------------------------------------------------------------------------------------------
# 4. Analogie / dichotomie
# ---------------------------------------------------------------------------------------------

def _segments_analogie(texte: str) -> tuple[str, str] | None:
    t = re.sub(r"\s+", " ", texte.replace("’", "'"))
    m = re.search(r"(?i)(.{3,160}?)[,\s]+(c'est (?:exactement |un peu |)comme|c'est pareil que|au même titre que|de même que|tout comme|reviendrait à|revient à|équivaut à|autant dire)\s+(.{3,160})", t)
    if not m:
        return None
    a = re.split(r"(?<=[.!?;:])\s", m.group(1))[-1].strip(" ,")
    b = re.split(r"[.!?;]", m.group(3))[0].strip(" ,")
    return (a, b) if a and b else None


def _options_dichotomie(texte: str) -> list[str]:
    t = re.sub(r"\s+", " ", texte.replace("’", "'"))
    for motif in (r"(?i)\bsoit\b(.{2,120}?)\bsoit\b(.{2,120}?)(?:[.!?;]|$)", r"(?i)\bou bien\b(.{2,120}?)\bou bien\b(.{2,120}?)(?:[.!?;]|$)",
                  r"(?i)\bou c'est\b(.{2,80}?)\bou c'est\b(.{2,80}?)(?:[.!?;]|$)"):
        m = re.search(motif, t)
        if m:
            return [m.group(1).strip(" ,"), m.group(2).strip(" ,")]
    return []


def analyser_analogie(texte: str, auteur: str = "?") -> tuple[str, str]:
    p = profiler(texte)
    corps = ["**Analogie ou dichotomie ?** Questions critiques, à discuter, pas un verdict.", citer("Message", auteur, texte, 300)]
    codes = []
    if "analogie" in p.indices:
        codes.append("analogie")
        seg = _segments_analogie(texte)
        corps.append(f"**Analogie** repérée (« {p.indices['analogie']} »)." + (f" Ce qu'on compare : « {extrait(seg[0], 90)} » ; ce à quoi on le compare : « {extrait(seg[1], 90)} »." if seg else ""))
        corps.append("Transcription : `A ≈ B, C(B) ⊢ C(A)`, valide seulement si A et B se ressemblent sur ce qui fonde C.")
        corps.append("1. Les deux cas se ressemblent-ils sur le point précis dont dépend la conclusion ?\n2. Quelle différence entre eux pourrait inverser la conclusion ?\n3. Existe-t-il un autre cas, tout aussi semblable, qui mènerait à la conclusion opposée ?")
    if "dichotomie" in p.indices:
        codes.append("dichotomie")
        opts = _options_dichotomie(texte)
        corps.append(f"**Alternative** repérée (« {extrait(p.indices['dichotomie'], 60)} »)." + (f" Options posées : « {extrait(opts[0], 70)} » / « {extrait(opts[1], 70)} »." if opts else ""))
        corps.append("Transcription : `A ∨ B, ¬A ⊢ B`, valide seulement si `A ∨ B` épuise les possibilités.")
        corps.append("1. Les options énumérées sont-elles les seules possibles ? En existe-t-il une troisième ?\n2. Sont-elles vraiment incompatibles, ou peut-on tenir les deux ?\n3. S'agit-il d'une question de degré présentée comme un choix binaire ?")
    if not codes:
        codes.append("rien")
        corps.append("Je ne repère ni marqueur d'analogie (« c'est comme », « autant dire »…) ni alternative close (« soit… soit », « ou bien… ou bien »…).")
        corps.append("Si le message en contient une sous une autre forme : pour une analogie, les cas se ressemblent-ils sur le point qui compte ? Pour une alternative, les options sont-elles exhaustives et exclusives ?")
    corps.append("-# D. Walton, C. Reed, F. Macagno, *Argumentation Schemes*, Cambridge University Press, 2008 (argument par analogie ; argument disjonctif).")
    corps.append(PIED_RETOUR)
    return borner("\n".join(corps)), "analogie:" + ",".join(codes)


# ---------------------------------------------------------------------------------------------
# 5. Procédés rhétoriques (catalogue JSON)
# ---------------------------------------------------------------------------------------------

def charger_catalogue(chemin: Path | None = None) -> list[dict]:
    donnees = json.loads((chemin or DOSSIER / "procedes.json").read_text(encoding="utf-8"))
    for s in donnees["procedes"]:
        s["_rx"] = _rx(*s["marqueurs"]) if s.get("marqueurs") else None
    return donnees["procedes"]


def trouver_procede(catalogue: list[dict], nom: str) -> dict | None:
    n = normaliser(nom).replace(" ", "-")
    for s in catalogue:
        if n == s["id"] or n in [normaliser(a).replace(" ", "-") for a in s.get("alias", [])]:
            return s
    for s in catalogue:  # préfixe sans ambiguïté
        if s["id"].startswith(n) and len(n) >= 4:
            return s
    return None


def _fiche(s: dict, indice: str | None = None) -> str:
    lignes = [f"**{s['nom']}**" + (f" (repéré : « {extrait(indice, 60)} »)" if indice else "") + f" : {s['definition']}"]
    lignes += [f"{i}. {q}" for i, q in enumerate(s["questions"], 1)]
    return "\n".join(lignes)


def analyser_procede(catalogue: list[dict], texte: str | None, auteur: str = "?", nom: str | None = None,
                     origine: tuple[str, str] | None = None) -> tuple[str, str]:
    """origine : (auteur, texte) du propos auquel le message répond, cité avant lui (homme de paille :
    confronter la reformulation au propos d'origine)."""
    corps = ["**Procédé rhétorique ?** Questions critiques, à discuter, pas un verdict."]
    if origine and origine[1]:
        corps.append(citer("Propos d'origine", origine[0], origine[1], 250))
    if texte:
        corps.append(citer("Réplique" if origine and origine[1] else "Message", auteur, texte, 300))
    if nom:
        s = trouver_procede(catalogue, nom)
        if not s:
            corps.append(f"Procédé inconnu : « {extrait(nom, 40)} ». Liste : " + ", ".join(f"`{x['id']}`" for x in catalogue) + ".")
            return borner("\n".join(corps)), "procede:inconnu"
        corps.append(_fiche(s))
        corps.append(f"-# {s['source']}")
        corps.append(PIED_RETOUR)
        return borner("\n".join(corps)), f"procede:{s['id']}"
    t, carte = normaliser_carte(texte or "")
    trouves = []
    for s in catalogue:
        i = chercher(s["_rx"], t, texte, carte) if s["_rx"] else None
        if i:
            trouves.append((s, i))
    if not trouves:
        corps.append("Rien à signaler sur ce point. (Le café, lui, reste exécrable.)")
        corps.append("Je ne repère aucun marqueur du catalogue dans ce message. Pour appliquer un procédé précis, répondez au message avec `!procede <nom>`.")
        corps.append("Procédés connus : " + ", ".join(f"`{x['id']}`" for x in catalogue) + ".")
        return borner("\n".join(corps)), "procede:rien"
    for s, i in trouves[:2]:
        corps.append(_fiche(s, i))
    corps.append("-# " + " ; ".join(dict.fromkeys(s["source"].rstrip(". ") for s, _ in trouves[:2])) + ".")
    corps.append(PIED_RETOUR)
    return borner("\n".join(corps)), "procede:" + ",".join(s["id"] for s, _ in trouves[:2])


def liste_procedes(catalogue: list[dict]) -> str:
    return borner("**Procédés du catalogue** (répondre à un message avec `!procede <nom>`) :\n" +
                  "\n".join(f"• `{s['id']}` : {s['nom']}" for s in catalogue))
