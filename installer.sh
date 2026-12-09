#!/bin/sh
# Installation en une ligne, dans la Console SSH du site Node.js d'Infomaniak (dépôts publics, aucun jeton GitHub) :
#   curl -fsSL https://raw.githubusercontent.com/lazonelibre1-alt/logicien/main/installer.sh | sh -s "JETON_DISCORD_DU_LOGICIEN"
# Effets :
#   1. met le magicien fougueux à jour depuis son dépôt (anciens fichiers gardés dans sauvegarde-<date>/) ;
#      jamais touchés : .env (jeton du mage), pylib, journaux, quiz_etat.json ;
#   2. installe le logicien dans le sous-dossier logicien/ du site, avec son propre .env ;
#   3. active la mise à jour automatique des deux bots (MAJ_DEPOT dans chaque .env).
# Relancer la commande est sans danger ; sans jeton Discord, celui déjà présent est conservé.
set -e
DISCORD="$1"
RACINE="${2:-$HOME}"
ARCHIVES="${ARCHIVES_GITHUB:-https://github.com}"
DEPOT_MAGE="lazonelibre1-alt/magicien-fougueux"
DEPOT_LOGICIEN="lazonelibre1-alt/logicien"
command -v tar >/dev/null 2>&1 || { echo "ERREUR : la commande tar est absente du serveur."; exit 1; }

# 0. Dossier du site du mage : lanceur.js + bot.py + mots_cles.json, hors sous-dossier logicien
MAGES=$(find "$RACINE" -maxdepth 6 -name mots_cles.json -not -path '*/node_modules/*' -not -path '*/pylib/*' -not -path '*/logicien/*' -not -path '*/sauvegarde-*' 2>/dev/null | while read -r f; do
  d=$(dirname "$f"); [ -f "$d/bot.py" ] && [ -f "$d/lanceur.js" ] && echo "$d"; done)
NB=$(printf '%s\n' "$MAGES" | grep -c . || true)
if [ "$NB" -ne 1 ]; then
  echo "ERREUR : $NB dossier(s) du magicien trouvé(s) sous $RACINE :"; printf '%s\n' "$MAGES"
  echo "Relancez en ajoutant le dossier parent du site à la fin : sh -s \"JETON\" /chemin"
  exit 1
fi
MAGE="$MAGES"
echo "Site : $MAGE"

telecharger() {  # $1 dépôt, $2 dossier cible
  T="$2/.archive.tar.gz"
  curl -fsSL "$ARCHIVES/$1/archive/refs/heads/main.tar.gz" -o "$T" || {
    rm -f "$T"; echo "ERREUR : téléchargement de $1 impossible (dépôt encore privé ?)"; exit 1; }
  tar -xzf "$T" -C "$2" --strip-components=1
  rm -f "$T"
}

regler_env() {  # $1 fichier .env, $2 dépôt ; remplace MAJ_DEPOT, conserve le reste
  touch "$1"
  grep -v '^MAJ_DEPOT=' "$1" > "$1.nouveau" || true
  printf 'MAJ_DEPOT=%s\n' "$2" >> "$1.nouveau"
  mv "$1.nouveau" "$1"
  chmod 600 "$1"
}

# 1. Magicien fougueux
SAUVE="$MAGE/sauvegarde-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$SAUVE"
for f in bot.py lanceur.js mots_cles.json quiz.json personnages.md requirements.txt; do
  [ -f "$MAGE/$f" ] && cp "$MAGE/$f" "$SAUVE/"
done
telecharger "$DEPOT_MAGE" "$MAGE"
grep -q "demarrerCompagnon" "$MAGE/lanceur.js" || { echo "ERREUR : lanceur du mage incomplet après téléchargement."; exit 1; }
regler_env "$MAGE/.env" "$DEPOT_MAGE"
grep -q '^DISCORD_TOKEN=.' "$MAGE/.env" && echo "Magicien : mis à jour (anciens fichiers dans $(basename "$SAUVE")), jeton conservé." \
  || echo "ATTENTION : le .env du magicien n'a pas de DISCORD_TOKEN."

# 2. Logicien
CIBLE="$MAGE/logicien"
mkdir -p "$CIBLE"
telecharger "$DEPOT_LOGICIEN" "$CIBLE"
for f in bot.py analyse.py lanceur.js procedes.json requirements.txt; do
  [ -f "$CIBLE/$f" ] || { echo "ERREUR : logicien/$f manquant après téléchargement."; exit 1; }
done
touch "$CIBLE/.env"
if [ -n "$DISCORD" ]; then
  grep -v '^DISCORD_TOKEN=' "$CIBLE/.env" > "$CIBLE/.env.tmp" || true
  printf 'DISCORD_TOKEN=%s\n' "$DISCORD" >> "$CIBLE/.env.tmp"
  mv "$CIBLE/.env.tmp" "$CIBLE/.env"
fi
grep -q '^GUILDE_ID=' "$CIBLE/.env" || printf 'GUILDE_ID=771360301815693352\n' >> "$CIBLE/.env"
regler_env "$CIBLE/.env" "$DEPOT_LOGICIEN"
grep -q '^DISCORD_TOKEN=.' "$CIBLE/.env" && echo "Logicien : installé, jeton présent." \
  || echo "ATTENTION : le logicien n'a pas de jeton Discord (relancez la commande avec le jeton)."

echo "Installation terminée. Dans le Manager Infomaniak : Arrêter, puis Redémarrer le site Node.js."
echo "Au redémarrage : le magicien démarre, puis le logicien (une à deux minutes la première fois)."
