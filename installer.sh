#!/bin/sh
# Installation du logicien DANS le site Node.js du magicien fougueux (Infomaniak n'autorise qu'un site Node.js).
# Le logicien vit dans le sous-dossier « logicien » du site ; le lanceur du mage le démarre à part.
# À lancer dans la Console SSH du site, en une seule ligne (remplacer le jeton Discord du logicien) :
#   D=JETON_DISCORD_DU_LOGICIEN; J=$(grep '^MAJ_JETON=' $(dirname $(find ~ -maxdepth 6 -name mots_cles.json -not -path '*/logicien/*' | head -1))/.env | cut -d= -f2-); \
#   curl -fsSL -H "Authorization: Bearer $J" -H "Accept: application/vnd.github.raw" \
#     https://api.github.com/repos/lazonelibre1-alt/logicien/contents/installer.sh | sh -s "$J" "$D"
# Effets : télécharge le logicien dans <site>/logicien, écrit son .env, met à jour le lanceur du mage s'il ne
# sait pas encore démarrer les compagnons. Le bot, le .env, les journaux et le quiz du mage ne sont pas touchés.
# Relancer la commande plus tard est sans danger (jeton Discord conservé si D est vide).
set -e
JETON="$1"
DISCORD="$2"
DEPOT="${3:-lazonelibre1-alt/logicien}"
DEPOT_MAGE="lazonelibre1-alt/magicien-fougueux"
RACINE="${4:-$HOME}"
API="${MAJ_API:-https://api.github.com}"

# 1. Dossier du site du mage : lanceur.js + bot.py + mots_cles.json, hors sous-dossier logicien
MAGES=$(find "$RACINE" -maxdepth 6 -name mots_cles.json -not -path '*/node_modules/*' -not -path '*/pylib/*' -not -path '*/logicien/*' 2>/dev/null | while read -r f; do
  d=$(dirname "$f"); [ -f "$d/bot.py" ] && [ -f "$d/lanceur.js" ] && echo "$d"; done)
NB=$(printf '%s\n' "$MAGES" | grep -c . || true)
if [ "$NB" -ne 1 ]; then
  echo "ERREUR : $NB dossier(s) du magicien trouvé(s) sous $RACINE :"; printf '%s\n' "$MAGES"
  echo "Relancez en ajoutant à la fin de la commande : $DEPOT /chemin/parent/du/site"
  exit 1
fi
MAGE="$MAGES"
CIBLE="$MAGE/logicien"
echo "Site du magicien : $MAGE"
echo "Dossier du logicien : $CIBLE"

# 2. Jeton GitHub : celui donné, sinon celui de la mise à jour automatique du mage
if [ -z "$JETON" ]; then JETON=$(grep '^MAJ_JETON=' "$MAGE/.env" 2>/dev/null | cut -d= -f2- || true); fi
if [ -z "$JETON" ]; then echo "ERREUR : aucun jeton GitHub (ni donné, ni dans $MAGE/.env)."; exit 1; fi
command -v tar >/dev/null 2>&1 || { echo "ERREUR : la commande tar est absente du serveur."; exit 1; }

# 3. Fichiers du logicien (archive de la branche main) ; .env, pylib, journaux et etat.json conservés
mkdir -p "$CIBLE"
ARCHIVE="$CIBLE/.archive.tar.gz"
curl -fsSL -H "Authorization: Bearer $JETON" "$API/repos/$DEPOT/tarball/main" -o "$ARCHIVE" || {
  rm -f "$ARCHIVE"; echo "ERREUR : téléchargement refusé. Le jeton GitHub du mage n'a sans doute pas accès au dépôt $DEPOT :"
  echo "ajoutez ce dépôt au jeton sur GitHub, ou relancez avec J=un_jeton_qui_y_a_accès."; exit 1; }
tar -xzf "$ARCHIVE" -C "$CIBLE" --strip-components=1
rm -f "$ARCHIVE"
for f in bot.py analyse.py lanceur.js procedes.json requirements.txt; do
  [ -f "$CIBLE/$f" ] || { echo "ERREUR : $f manquant après téléchargement."; exit 1; }
done
echo "Fichiers du logicien : installés."

# 4. .env du logicien
touch "$CIBLE/.env"
grep -v -e '^MAJ_' -e '^GUILDE_ID=' "$CIBLE/.env" > "$CIBLE/.env.nouveau" || true
if [ -n "$DISCORD" ]; then
  grep -v '^DISCORD_TOKEN=' "$CIBLE/.env.nouveau" > "$CIBLE/.env.tmp" || true; mv "$CIBLE/.env.tmp" "$CIBLE/.env.nouveau"
  printf 'DISCORD_TOKEN=%s\n' "$DISCORD" >> "$CIBLE/.env.nouveau"
fi
printf 'GUILDE_ID=771360301815693352\nMAJ_DEPOT=%s\nMAJ_JETON=%s\n' "$DEPOT" "$JETON" >> "$CIBLE/.env.nouveau"
if [ -n "$MAJ_API" ]; then printf 'MAJ_API=%s\n' "$MAJ_API" >> "$CIBLE/.env.nouveau"; fi
mv "$CIBLE/.env.nouveau" "$CIBLE/.env"
chmod 600 "$CIBLE/.env"
grep -q '^DISCORD_TOKEN=.' "$CIBLE/.env" && echo "Jeton Discord du logicien : présent." || echo "ATTENTION : jeton Discord du logicien absent (relancez avec D=...)."

# 5. Lanceur du mage : doit savoir démarrer les compagnons
if grep -q "demarrerCompagnon" "$MAGE/lanceur.js"; then
  echo "Lanceur du magicien : déjà à jour."
else
  curl -fsS -H "Authorization: Bearer $JETON" -H "Accept: application/vnd.github.raw" \
    "$API/repos/$DEPOT_MAGE/contents/lanceur.js" -o "$MAGE/lanceur.js.nouveau" || { rm -f "$MAGE/lanceur.js.nouveau"; echo "ERREUR : lanceur du mage non téléchargé."; exit 1; }
  grep -q "demarrerCompagnon" "$MAGE/lanceur.js.nouveau" || { rm -f "$MAGE/lanceur.js.nouveau"; echo "ERREUR : le lanceur du mage sur GitHub ne gère pas encore les compagnons."; exit 1; }
  cp "$MAGE/lanceur.js" "$MAGE/lanceur.js.ancien"
  mv "$MAGE/lanceur.js.nouveau" "$MAGE/lanceur.js"
  echo "Lanceur du magicien : mis à jour (l'ancien est gardé sous lanceur.js.ancien)."
fi
echo "Installation terminée. Dans le Manager Infomaniak, cliquez sur Run (ou redémarrez le site) :"
echo "le magicien redémarre, puis démarre le logicien (une à deux minutes la première fois)."
