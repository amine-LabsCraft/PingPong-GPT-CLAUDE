# Ping-pong Claude ⇄ ChatGPT

<p align="center">
  <img src="docs/pingpong.svg" width="100%" alt="Animation : Claude écrit le prompt, ChatGPT fait le travail et rend son rapport, Claude vérifie puis relance">
</p>

<p align="center">
  <b>Une IA sert, l'autre renvoie. Toi, tu regardes le match.</b>
</p>

<p align="center">
  <a href="#les-règles-du-jeu">Règles</a> &nbsp;|&nbsp;
  <a href="#lance-ta-première-partie">Première partie</a> &nbsp;|&nbsp;
  <a href="#choisis-ton-coup">Commandes</a> &nbsp;|&nbsp;
  <a href="#change-les-règles">Réglages</a> &nbsp;|&nbsp;
  <a href="#reste-maître-du-terrain">Sécurité</a>
</p>

## Les règles du jeu

| | Claude, le chef | ChatGPT, l'exécutant |
|---|---|---|
| **Service** | Il écrit un prompt précis | |
| **Retour** | | Il fait le travail dans ton dossier, puis dit « j'ai terminé » avec son rapport |
| **Contrôle** | Il ouvre les fichiers et vérifie pour de vrai | |
| **Échange suivant** | Il relance avec ce qui manque ou peut être amélioré | |
| **Balle de match** | Il dit **DONE** quand il ne reste rien à ajouter | |

Envie d'inverser les camps ? Ajoute `--lead gpt` : ChatGPT devient le chef et Claude fait le travail.

## Lance ta première partie

<p align="center">
  <img src="docs/terminal.svg" width="100%" alt="Animation d'un terminal : la commande est tapée, Claude écrit le prompt, ChatGPT crée deux fichiers et lance le test, Claude les relit et déclare la partie terminée">
</p>

**1. Récupère le projet**

```powershell
git clone https://github.com/amine-LabsCraft/PingPong-GPT-CLAUDE
```

**2. Échauffe les joueurs** : cette commande vérifie que Claude et ChatGPT répondent tous les deux.

```powershell
python pingpong.py --check
```

**3. Joue** : double-clique sur `lancer.bat`. Il te demande la tâche, le chef, le dossier et le nombre
de tours, puis la partie commence.

Le résultat arrive dans le dossier de travail, et toute la conversation dans `runs/.../journal.md`.

<details>
<summary><b>Il me manque Claude Code ou Codex</b></summary>

Il te faut Python 3.10 ou plus, et les deux outils officiels :

```powershell
npm install -g @anthropic-ai/claude-code @openai/codex
```

Lance ensuite `claude` une fois pour te connecter, puis `codex login` (« Sign in with ChatGPT »).

**Aucune clé API** : le script joue avec tes abonnements.

| IA | Outil | Connexion |
|---|---|---|
| Claude | `claude -p` | Claude Code, compte Claude Pro |
| ChatGPT | `codex exec` | Codex CLI, « Sign in with ChatGPT » |

Il retire même `ANTHROPIC_API_KEY` et `OPENAI_API_KEY` de l'environnement des deux outils. Pour les
garder, ajoute `--use-api-keys`.

</details>

> **Envie d'essayer sans rien lancer ?** Ouvre [`docs/index.html`](docs/index.html) dans ton navigateur
> après avoir cloné le projet : la page rejoue une partie d'exemple et compose ta commande.

## Choisis ton coup

Le coup classique, Claude chef et ChatGPT au travail :

```powershell
python pingpong.py "Crée une API FastAPI de todo-list avec tests pytest"
```

Clique sur la situation qui te ressemble :

<details>
<summary><b>Je veux que ChatGPT soit le chef, sur un de mes projets</b></summary>

La tâche peut aussi venir d'un fichier :

```powershell
python pingpong.py --lead gpt --workdir "C:\chemin\vers\mon\projet" taches\exemple.md
```

</details>

<details>
<summary><b>Je veux valider chaque échange</b></summary>

```powershell
python pingpong.py --pause "Améliore le README et ajoute des tests"
```

À chaque pause : Entrée pour continuer, un texte pour ajouter une remarque au prompt, `q` pour arrêter.

</details>

<details>
<summary><b>Je veux parler aux IA pendant qu'elles jouent</b></summary>

Sans `--pause`, tu peux quand même intervenir à tout moment :

- **`note.txt`** : écris une remarque dans un fichier `note.txt` à côté de `pingpong.py`. Elle est
  ajoutée au prochain message (au chef ou à l'exécutant), puis archivée dans le dossier du run.
- **`stop.txt`** : crée ce fichier pour arrêter proprement après l'étape en cours (reprise avec `--resume last`).
- **Ctrl+C** : arrêt immédiat, reprise possible aussi.

</details>

<details>
<summary><b>La partie s'est arrêtée, je veux la reprendre</b></summary>

Après un Ctrl+C, une limite d'usage ou la limite de tours, elle repart de la même étape :

```powershell
python pingpong.py --resume last --max-rounds 15
```

</details>

<details>
<summary><b>Je veux revoir mes anciennes parties</b></summary>

```powershell
python pingpong.py --list
```

Le numéro affiché marche aussi pour reprendre : `--resume 2`.

Chaque run crée `runs/<date>-<chef>-lead/` :

- `journal.md` : toute la conversation (analyses du chef, prompts, rapports) ;
- `FINAL.md` : la conclusion du chef quand il déclare DONE ;
- `state.json` : l'état et les conversations, pour `--resume` ;
- `claude_stderr.log`, `codex_stderr.log` : logs techniques.

Chaque IA garde **sa propre conversation** d'un tour à l'autre : le chef se souvient de ce qu'il a
déjà demandé et vérifié, l'exécutant de ce qu'il a déjà fait.

Les abonnements ont des limites d'usage : si une limite est atteinte, le script s'arrête proprement
et `--resume last` repart de la même étape.

</details>

<details>
<summary><b>Je veux voir toutes les options</b></summary>

| Option | Raccourci | Rôle |
|---|---|---|
| `--lead claude\|gpt` | `-l` | qui écrit les prompts et vérifie |
| `--workdir DOSSIER` | `-w` | dossier où les IA travaillent (défaut `./workspace`) |
| `--max-rounds N` | `-n` | nombre max de tours d'exécution (défaut 8) |
| `--pause` | `-p` | pause entre chaque échange |
| `--resume last\|N\|dossier` | `-r` | reprendre un run |
| `--mode safe\|full` | | `safe` par défaut, voir « Reste maître du terrain » plus bas |
| `--claude-model`, `--gpt-model`, `--gpt-effort` | | modèles et effort de raisonnement |
| `--lead-instructions "..."`, `--worker-instructions "..."` | | consignes en plus pour le chef / l'exécutant |
| `--check`, `--list` | | tester les deux IA, lister les runs |

</details>

## Change les règles

<details>
<summary><b>Les réglages par défaut (<code>pingpong.json</code>)</b></summary>

Tous les réglages par défaut sont dans `pingpong.json` (les options de la ligne de commande les remplacent) :

- `lead`, `workdir`, `max_rounds`, `mode`, `pause` ;
- `gpt_model`, `gpt_effort`, `claude_model` ;
- `lead_instructions`, `worker_instructions` : tes consignes permanentes (ex. « code en anglais,
  commentaires en français », « utilise uniquement la bibliothèque standard ») ;
- `claude_allowed_tools` : les commandes shell que Claude peut lancer en mode `safe` ;
- `timeout`, `retries`, `bell` (bip à la fin).

> **Quel modèle ChatGPT ?** `pingpong.json` utilise `gpt-5.6-luna`, testé et fonctionnel. D'autres
> modèles peuvent être refusés selon ton compte ou ta version de Codex. Si tu en changes, vérifie
> avec `--check`.

</details>

<details>
<summary><b>Les prompts envoyés aux IA (dossier <code>prompts/</code>)</b></summary>

Les messages envoyés aux IA sont des fichiers modifiables :

| Fichier | Quand |
|---|---|
| `chef_intro.md` | premier message au chef (rôle, objectif, format de réponse) |
| `chef_suite.md` | à chaque tour : le rapport de l'exécutant envoyé au chef |
| `chef_reformat.md` | si le chef ne respecte pas le format |
| `executant_intro.md` | premier message à l'exécutant (rôle, format du rapport) |
| `executant_tache.md` | chaque nouvelle tâche envoyée à l'exécutant |

Variables disponibles : `{lead}`, `{worker}`, `{task}`, `{workdir}`, `{round}`, `{max_rounds}`,
`{left}`, `{prompt}`, `{report}`, `{user_note}`, `{instructions}`. Garde les marqueurs
`<<<STATUT>>>`, `<<<PROMPT>>>`, etc. dans les prompts du chef : le script s'en sert pour lire ses réponses.
Supprime un fichier pour revenir au prompt d'origine.

</details>

## Reste maître du terrain

- **`safe` (défaut)** : les IA modifient les fichiers du dossier de travail. ChatGPT lance ses
  commandes dans le sandbox de Codex. Claude ne lance que les commandes listées dans
  `claude_allowed_tools` (par défaut : les commandes de test Python).
- **`full`** : tout est autorisé sans confirmation (commandes, réseau, fichiers hors du dossier).
  À utiliser seulement sur un dossier dédié, idéalement versionné avec git.
- Le chef n'a pas le droit de modifier les fichiers : il vérifie, l'exécutant corrige.
- Conseil : fais `git init` dans le dossier de travail pour pouvoir revoir ou annuler les changements.

## Auteur

<p align="center">
  <img src="docs/signature.svg" width="100%" alt="Amine Ait Ali : une balle de ping-pong rebondit sur le nom et pose les points sur les i">
</p>

<p align="center">
  <a href="https://github.com/amine-LabsCraft"><img src="docs/raquette-github.svg" width="190" alt="GitHub d'Amine Ait Ali"></a>
  &nbsp;&nbsp;
  <a href="https://amine-aitali-5752.netlify.app/"><img src="docs/raquette-portfolio.svg" width="190" alt="Portfolio d'Amine Ait Ali"></a>
</p>

<p align="center">
  La balle est dans ton camp : projet sous <a href="LICENSE">licence MIT</a>.
</p>
