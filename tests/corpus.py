"""Tests de non-régression du moteur d'analyse : python tests/corpus.py <dossier du bot>

Chaque ligne des fichiers tests/corpus/*.jsonl est un cas : textes analysés, fragments de code attendus
(« attendu ») et interdits (« interdit »). Un 👎 sur Discord devient un cas ici, puis on corrige les motifs
jusqu'à ce que tout le corpus repasse.
"""
import json
import sys
from pathlib import Path

DOSSIER = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DOSSIER))
import analyse as A  # noqa: E402
import declencheurs as D  # noqa: E402

CAT = A.charger_catalogue(DOSSIER / "procedes.json")
CFG = D.charger(DOSSIER / "declencheurs.json")


def mot_code(texte: str) -> tuple[str, str]:
    det = D.detecter(CFG, texte)
    return "", (det.id + (",nominal" if det.nominal else "")) if det else "aucun"

FONCTIONS = {
    "acote": lambda t: A.analyser_a_cote(t[0], t[1], "A", "B"),
    "tendance": lambda t: A.analyser_tendance(t[0], t[1] if len(t) > 1 else None, "A", "B"),
    "analogie": lambda t: A.analyser_analogie(t[0], "A"),
    "procede": lambda t: A.analyser_procede(CAT, t[0], "A"),
    "sujet": lambda t: A.analyser_sujet(t[0], t[1:], "essai"),
    "declencheurs": lambda t: mot_code(t[0]),
}


def main() -> int:
    total, echecs = 0, []
    for fichier in sorted((DOSSIER / "tests" / "corpus").glob("*.jsonl")):
        f = FONCTIONS[fichier.stem]
        for n, ligne in enumerate(fichier.read_text(encoding="utf-8").splitlines(), 1):
            if not ligne.strip():
                continue
            cas = json.loads(ligne)
            texte, code = f(cas["textes"])
            total += 1
            manquants = [a for a in cas.get("attendu", []) if a not in code]
            interdits = [i for i in cas.get("interdit", []) if i in code]
            if manquants or interdits or len(texte) > 2000:
                echecs.append(f"{fichier.name}:{n} {cas['id']} code={code} manquants={manquants} interdits={interdits} longueur={len(texte)}")
    for e in echecs:
        print("  ÉCHEC", e)
    print(f"Corpus : {total - len(echecs)}/{total} cas conformes.")
    return 1 if echecs else 0


if __name__ == "__main__":
    sys.exit(main())
