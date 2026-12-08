#!/bin/sh
# Installation unique du logicien sur un site Node.js d'Infomaniak (après création du site depuis le zip).
# À lancer dans la Console SSH du site, en une seule ligne (remplacer les deux jetons) :
#   J=JETON_GITHUB; D=JETON_DISCORD; curl -fsSL -H "Authorization: Bearer $J" -H "Accept: application/vnd.github.raw" \
#     https://api.github.com/repos/lazonelibre1-alt/logicien/contents/installer.sh | sh -s "$J" "$D"
# Effet : écrit le fichier .env du logicien (jeton Discord, serveur, mise à jour automatique) et remplace
# lanceur.js par celui du dépôt. Rien d'autre n'est touché ; le magicien fougueux n'est pas concerné.
set -e
JETON="$1"
DISCORD="$2"
DEPOT="${3:-lazonelibre1-alt/logicien}"
RACINE="${4:-$HOME}"
API="${MAJ_API:-https://api.github.com}"
if [ -z "$JETON" ]; then echo "ERREUR : jeton GitHub absent (J=...)."; exit 1; fi

# Dossier du logicien : celui qui contient lanceur.js, bot.py ET analyse.py (le dossier du mage n'a pas analyse.py)
DOSSIERS=$(find "$RACINE" -maxdepth 6 -name analyse.py -not -path '*/node_modules/*' -not -path '*/pylib/*' 2>/dev/null | while read -r f; do
  d=$(dirname "$f"); [ -f "$d/bot.py" ] && [ -f "$d/lanceur.js" ] && echo "$d"; done)
NB=$(printf '%s\n' "$DOSSIERS" | grep -c . || true)
if [ "$NB" -ne 1 ]; then
  echo "ERREUR : $NB dossier(s) du logicien trouvé(s) sous $RACINE :"; printf '%s\n' "$DOSSIERS"
  echo "Relancez en ajoutant à la fin de la commande : $DEPOT /chemin/du/dossier"
  exit 1
fi
cd "$DOSSIERS"
echo "Dossier du logicien : $DOSSIERS"

curl -fsS -H "Authorization: Bearer $JETON" -H "Accept: application/vnd.github.raw" \
  "$API/repos/$DEPOT/contents/lanceur.js" -o lanceur.js.nouveau || { echo "ERREUR : téléchargement refusé (jeton GitHub sans accès au dépôt $DEPOT ?)"; rm -f lanceur.js.nouveau; exit 1; }
grep -q "verifierMaj" lanceur.js.nouveau || { echo "ERREUR : lanceur.js reçu incomplet"; rm -f lanceur.js.nouveau; exit 1; }
mv lanceur.js.nouveau lanceur.js

touch .env
grep -v -e '^MAJ_' -e '^GUILDE_ID=' .env > .env.nouveau || true
if [ -n "$DISCORD" ]; then
  grep -v '^DISCORD_TOKEN=' .env.nouveau > .env.tmp || true; mv .env.tmp .env.nouveau
  printf 'DISCORD_TOKEN=%s\n' "$DISCORD" >> .env.nouveau
fi
printf 'GUILDE_ID=771360301815693352\nMAJ_DEPOT=%s\nMAJ_JETON=%s\n' "$DEPOT" "$JETON" >> .env.nouveau
mv .env.nouveau .env
chmod 600 .env
grep -q '^DISCORD_TOKEN=.' .env && echo "Jeton Discord : présent." || echo "ATTENTION : DISCORD_TOKEN absent de .env (relancez avec D=...)."
echo "Installation terminée. Dans le Manager Infomaniak, cliquez sur Run (ou redémarrez le site)."
