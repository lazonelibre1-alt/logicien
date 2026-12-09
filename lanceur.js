// Lanceur du logicien pour un « site Node.js » Infomaniak.
// Infomaniak garde ce programme allumé. Lui-même :
//   1. trouve Python 3 sur le serveur ;
//   2. installe une fois les composants du bot (requirements.txt) dans le dossier pylib ;
//   3. démarre bot.py et le relance s'il s'arrête ;
//   4. répond sur le port PORT fourni par Infomaniak (page d'état du bot) ;
//   5. mise à jour automatique (si MAJ_DEPOT figure dans .env ; MAJ_JETON seulement pour un dépôt privé) : toutes les 10 minutes, il
//      compare les fichiers du dépôt GitHub privé à ceux du dossier, télécharge ceux qui ont changé et
//      redémarre le bot. Jamais touchés : .env, pylib, journaux, etat.json.
// Tout ce qu'il fait s'affiche dans la console d'exécution d'Infomaniak et dans journaux/arrets.log.
"use strict";
const http = require("http");
const { spawn, spawnSync } = require("child_process");
const crypto = require("crypto");
const fs = require("fs");
const path = require("path");

const DOSSIER = __dirname;
const PYLIB = path.join(DOSSIER, "pylib");
const JOURNAL = path.join(DOSSIER, "journaux", "arrets.log");
const PORT = Number(process.env.PORT || 3000);
const CANDIDATS = [process.env.PYTHON_BOT, "python3", "/usr/bin/python3", "/usr/local/bin/python3",
  "python3.13", "python3.12", "python3.11", "python3.10", "python3.9", "python"].filter(Boolean);

let python = null, enfant = null, demarrages = 0, dernierCode = null, depuis = null, attente = 15, etatTexte = "démarrage";
let relanceImmediate = false, versionDepot = null, derniereMaj = null;

// ---- mise à jour automatique depuis GitHub -------------------------------------------------
const PROTEGES = [/^\.env/, /^pylib\//, /^journaux\//, /^etat\.json$/, /^etat\.tmp$/, /^node_modules\//, /^\.git\//, /^\.maj/];

function lireEnv() {
  const conf = {};
  try {
    for (const ligne of fs.readFileSync(path.join(DOSSIER, ".env"), "utf8").split(/\r?\n/)) {
      const m = ligne.match(/^\s*([A-Z_][A-Z0-9_]*)\s*=\s*(.*?)\s*$/);
      if (m) conf[m[1]] = m[2].replace(/^["']|["']$/g, "");
    }
  } catch (_) {}
  return { ...conf, ...Object.fromEntries(Object.entries(process.env).filter(([k]) => k.startsWith("MAJ_"))) };
}

function shaGit(fichier) {  // empreinte « blob » de Git : permet de comparer sans télécharger
  try {
    const contenu = fs.readFileSync(fichier);
    return crypto.createHash("sha1").update(`blob ${contenu.length}\0`).update(contenu).digest("hex");
  } catch (_) { return null; }
}

async function appelGitHub(conf, chemin, accept = "application/vnd.github+json") {
  const api = conf.MAJ_API || "https://api.github.com";
  const r = await fetch(`${api}${chemin}`, {
    headers: { ...(conf.MAJ_JETON ? { Authorization: `Bearer ${conf.MAJ_JETON}` } : {}), Accept: accept, "User-Agent": "logicien-lanceur",
               "X-GitHub-Api-Version": "2022-11-28" },
    signal: AbortSignal.timeout(60000),
  });
  if (!r.ok) throw new Error(`GitHub ${chemin} : HTTP ${r.status} ${(await r.text()).slice(0, 200)}`);
  return r;
}

async function verifierMaj(motif) {
  const conf = lireEnv();
  if (!conf.MAJ_DEPOT) return false;  // dépôt public : MAJ_JETON facultatif
  const branche = conf.MAJ_BRANCHE || "main";
  try {
    const sha = (await (await appelGitHub(conf, `/repos/${conf.MAJ_DEPOT}/commits/${branche}`, "application/vnd.github.sha")).text()).trim();
    derniereMaj = new Date().toISOString();
    if (sha === versionDepot) return false;
    const arbre = await (await appelGitHub(conf, `/repos/${conf.MAJ_DEPOT}/git/trees/${sha}?recursive=1`)).json();
    if (arbre.truncated) throw new Error("arbre du dépôt tronqué");
    const changes = [];
    for (const e of arbre.tree) {
      if (e.type !== "blob" || PROTEGES.some((re) => re.test(e.path)) || e.path.includes("..")) continue;
      const local = path.join(DOSSIER, e.path);
      if (shaGit(local) === e.sha) continue;
      const blob = await (await appelGitHub(conf, `/repos/${conf.MAJ_DEPOT}/git/blobs/${e.sha}`, "application/vnd.github.raw")).arrayBuffer();
      const contenu = Buffer.from(blob);
      const verif = crypto.createHash("sha1").update(`blob ${contenu.length}\0`).update(contenu).digest("hex");
      if (verif !== e.sha) throw new Error(`${e.path} : contenu reçu incomplet`);
      fs.mkdirSync(path.dirname(local), { recursive: true });
      fs.writeFileSync(local + ".maj-tmp", contenu);
      fs.renameSync(local + ".maj-tmp", local);  // remplacement atomique
      changes.push(e.path);
    }
    versionDepot = sha;
    fs.writeFileSync(path.join(DOSSIER, ".maj_version"), sha);
    if (!changes.length) { noter(`mise à jour (${motif}) : déjà à jour (${sha.slice(0, 7)})`); return false; }
    noter(`mise à jour (${motif}) vers ${sha.slice(0, 7)} : ${changes.join(", ")}`);
    if (changes.includes("lanceur.js")) noter("lanceur.js a changé : effectif au prochain redémarrage du site (bouton Run)");
    return changes.some((c) => c !== "lanceur.js");
  } catch (err) {
    noter(`mise à jour impossible (${motif}) : ${err.message} ; le bot continue avec ses fichiers actuels`);
    return false;
  }
}

async function boucleMaj() {
  const minutes = Number(lireEnv().MAJ_MINUTES || 10);
  setTimeout(async () => {
    if (await verifierMaj("contrôle périodique") && enfant) {
      noter("redémarrage du bot pour appliquer la mise à jour");
      relanceImmediate = true;
      enfant.kill("SIGTERM");
    }
    boucleMaj();
  }, Math.max(1, minutes) * 60000);
}

function noter(texte) {
  const ligne = `${new Date().toISOString()} : [logicien] ${texte}\n`;
  process.stdout.write(ligne);
  try { fs.mkdirSync(path.dirname(JOURNAL), { recursive: true }); fs.appendFileSync(JOURNAL, ligne); } catch (_) {}
}

function trouverPython() {
  for (const c of CANDIDATS) {
    const r = spawnSync(c, ["-c", "import sys; print('%d.%d' % sys.version_info[:2])"], { encoding: "utf8" });
    if (r.status === 0) {
      const [maj, min] = r.stdout.trim().split(".").map(Number);
      if (maj === 3 && min >= 9) { noter(`Python ${r.stdout.trim()} trouvé : ${c}`); return c; }
      noter(`${c} est trop ancien (${r.stdout.trim()}), il faut Python 3.9 ou plus`);
    }
  }
  return null;
}

function installerComposants() {
  const exigences = fs.readFileSync(path.join(DOSSIER, "requirements.txt"), "utf8");
  const empreinte = crypto.createHash("sha256").update(python + "\n" + exigences).digest("hex");
  const repere = path.join(PYLIB, ".installe");
  if (fs.existsSync(repere) && fs.readFileSync(repere, "utf8") === empreinte) return true;
  noter("installation des composants du bot (une à deux minutes, une seule fois)…");
  fs.rmSync(PYLIB, { recursive: true, force: true });
  // pip du serveur s'il existe, sinon celui fourni dans outils/ (exécutable directement depuis le .whl)
  const pipServeur = spawnSync(python, ["-m", "pip", "--version"], { encoding: "utf8" }).status === 0;
  const roue = fs.readdirSync(path.join(DOSSIER, "outils")).find((f) => /^pip-.*\.whl$/.test(f));
  const pip = pipServeur ? ["-m", "pip"] : [path.join(DOSSIER, "outils", roue, "pip")];
  noter(pipServeur ? "pip du serveur utilisé" : `pip absent du serveur : utilisation de outils/${roue}`);
  const r = spawnSync(python, [...pip, "install", "--disable-pip-version-check", "--no-cache-dir",
    "--target", PYLIB, "-r", "requirements.txt"], { cwd: DOSSIER, encoding: "utf8" });
  if (r.status !== 0) {
    noter(`échec de l'installation des composants :\n${(r.stdout || "") + (r.stderr || "") || (r.error && r.error.message)}`);
    return false;
  }
  fs.writeFileSync(repere, empreinte);
  noter("composants installés");
  return true;
}

function relancerPlusTard(motif) {
  if (relanceImmediate) { relanceImmediate = false; attente = 15; noter(`${motif}, relance immédiate`); return setTimeout(demarrer, 1000); }
  if (Date.now() - (depuis || 0) > 600000) attente = 15;
  const delai = attente;
  attente = Math.min(attente * 2, 600);
  etatTexte = `${motif}, nouvel essai dans ${delai} s`;
  noter(etatTexte);
  setTimeout(demarrer, delai * 1000);
}

function demarrer() {
  depuis = Date.now();
  if (!fs.existsSync(path.join(DOSSIER, ".env")) && !process.env.DISCORD_TOKEN) {
    noter("ATTENTION : fichier .env absent du dossier du site : le bot n'a pas de jeton");
  }
  python = python || trouverPython();
  if (!python) return relancerPlusTard("Python 3 introuvable sur le serveur");
  if (!installerComposants()) return relancerPlusTard("composants non installés");
  demarrages += 1;
  noter(`démarrage du bot (n° ${demarrages})`);
  etatTexte = "en marche";
  enfant = spawn(python, ["bot.py"], {
    cwd: DOSSIER, stdio: "inherit",
    env: { ...process.env, PYTHONPATH: PYLIB, PYTHONUNBUFFERED: "1", ANTI_VEILLE: "0",
           TZ: process.env.TZ || "Europe/Brussels" },
  });
  enfant.on("error", (err) => noter(`impossible de lancer ${python} : ${err.message}`));
  enfant.on("exit", (code, signal) => {
    dernierCode = code === null ? signal : code;
    enfant = null;
    relancerPlusTard(`bot arrêté (code ${dernierCode})`);
  });
}

http.createServer((req, res) => {
  const etat = enfant ? `en marche depuis ${Math.round((Date.now() - depuis) / 1000)} s` : etatTexte;
  res.writeHead(200, { "Content-Type": "text/plain; charset=utf-8" });
  res.end(`Le logicien : ${etat}. Démarrages : ${demarrages}.` +
          (versionDepot ? ` Version du dépôt : ${versionDepot.slice(0, 7)} (contrôle : ${derniereMaj}).` : "") + "\n");
}).listen(PORT, () => noter(`lanceur prêt, port ${PORT}`));

function quitter() { if (enfant) enfant.kill("SIGTERM"); process.exit(0); }
process.on("SIGTERM", quitter);
process.on("SIGINT", quitter);
try { versionDepot = fs.readFileSync(path.join(DOSSIER, ".maj_version"), "utf8").trim() || null; } catch (_) {}
verifierMaj("démarrage").finally(() => { demarrer(); boucleMaj(); });
