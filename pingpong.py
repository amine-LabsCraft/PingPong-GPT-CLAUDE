#!/usr/bin/env python3
"""
Ping-pong Claude <-> ChatGPT (Codex)
====================================

Un agent CHEF (lead) et un agent EXECUTANT (worker) collaborent en boucle :

    1. le chef écrit un prompt                        (lead)
    2. l'exécutant travaille dans le dossier           (worker)
    3. l'exécutant dit "j'ai terminé" + son rapport    (worker)
    4. le chef vérifie réellement le travail           (lead)
    5. le chef réfléchit : quoi améliorer / continuer  (lead)
    6. le chef relance un nouveau prompt               (lead)
    ... jusqu'à ce que le chef déclare DONE.

Utilise les ABONNEMENTS (pas de clé API) via les CLI officielles :
  - Claude  -> `claude -p`   (Claude Code, compte Claude Pro)
  - ChatGPT -> `codex exec`  (Codex CLI, compte ChatGPT)

Le plus simple : double-clic sur lancer.bat (ou `python pingpong.py` sans argument).
Voir README.md pour toutes les options.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUNS = ROOT / "runs"
PROMPTS = ROOT / "prompts"
CONFIG_FILE = ROOT / "pingpong.json"

# Valeurs par défaut ; pingpong.json les remplace ; la ligne de commande remplace pingpong.json.
DEFAULTS = {
    "lead": "claude",
    "workdir": "workspace",
    "max_rounds": 8,
    "mode": "safe",
    "pause": False,
    "claude_model": None,
    "gpt_model": None,
    "gpt_effort": None,
    "claude_permission": None,
    "claude_allowed_tools": [],
    "codex_sandbox": None,
    "lead_instructions": "",
    "worker_instructions": "",
    "timeout": 3600,
    "retries": 2,
    "use_api_keys": False,
    "bell": True,
}

# ----------------------------------------------------------------------------
# Affichage console
# ----------------------------------------------------------------------------
if os.name == "nt":
    os.system("")  # active les couleurs ANSI dans la console Windows
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

C = {
    "reset": "\033[0m", "dim": "\033[2m", "bold": "\033[1m",
    "claude": "\033[38;5;208m", "gpt": "\033[38;5;42m",
    "red": "\033[31m", "yellow": "\033[33m", "cyan": "\033[36m",
}
NAMES = {"claude": "Claude", "gpt": "ChatGPT"}


def say(msg: str = "", color: str = "reset") -> None:
    print(f"{C.get(color, '')}{msg}{C['reset']}", flush=True)


def banner(msg: str, color: str) -> None:
    line = "=" * 78
    say(f"\n{line}\n {msg}\n{line}", color)


def short(text, n: int = 160) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 3] + "..."


def render(template: str, **kw) -> str:
    """Remplace {nom} par sa valeur, sans toucher aux autres accolades (code, JSON...)."""
    return re.sub(r"\{(\w+)\}", lambda m: str(kw[m.group(1)]) if m.group(1) in kw else m.group(0),
                  template)


# ----------------------------------------------------------------------------
# Prompts (modifiables dans le dossier prompts/)
# ----------------------------------------------------------------------------
BUILTIN_PROMPTS = {
    "chef_intro": """Tu es le CHEF DE PROJET (lead) dans une collaboration "ping-pong" entre deux IA :
toi ({lead}) et {worker} (l'EXÉCUTANT). Un orchestrateur automatique transmet les messages entre vous.

Dossier de travail : {workdir}

OBJECTIF GLOBAL DE L'UTILISATEUR :
\"\"\"
{task}
\"\"\"
{instructions}
TON RÔLE À CHAQUE TOUR :
1. Premier tour : analyse l'objectif, inspecte le dossier, découpe le travail en étapes,
   puis écris le PREMIER prompt pour {worker} (une étape cohérente, pas tout d'un coup si c'est gros).
2. Tours suivants : tu reçois le rapport de {worker}. VÉRIFIE RÉELLEMENT son travail
   (lis les fichiers, lance les tests/commandes si tu peux). Ne crois pas le rapport sur parole.
3. RÉFLÉCHIS : qu'est-ce qui manque, est faux, fragile, ou peut être amélioré ?
4. Écris le PROCHAIN prompt pour {worker} : précis, autonome (il ne voit que ce prompt),
   avec des critères d'acceptation vérifiables.
- Ne modifie PAS les fichiers toi-même : c'est le travail de {worker}.
- Déclare DONE seulement quand l'objectif est atteint, vérifié, et qu'il ne reste rien d'utile à ajouter.
  N'invente pas de travail inutile juste pour continuer.
- Tu disposes d'au maximum {max_rounds} tours d'exécution au total : planifie en conséquence.

FORMAT DE RÉPONSE OBLIGATOIRE (termine TOUJOURS ta réponse par ce bloc exact) :
<<<ANALYSE>>>
(ta vérification et ta réflexion, concises)
<<<STATUT>>>
CONTINUE   (ou DONE)
<<<PROMPT>>>
(le prompt complet pour {worker} ; laisse vide si DONE)
<<<FIN>>>

C'est le tour 1 : commence.""",

    "chef_suite": """Tour {round} — {worker} dit qu'il a TERMINÉ. Voici son rapport :

<<<RAPPORT DE {worker_up}>>>
{report}
<<<FIN DU RAPPORT>>>
{user_note}
Maintenant : 1) vérifie réellement le travail dans le dossier, 2) réfléchis à ce qui reste ou peut
être amélioré, 3) réponds avec le FORMAT OBLIGATOIRE (<<<ANALYSE>>> / <<<STATUT>>> / <<<PROMPT>>> / <<<FIN>>>).
Il reste au maximum {left} tour(s) d'exécution : priorise.""",

    "chef_reformat": """Ta réponse précédente ne respecte pas le format obligatoire. Réponds UNIQUEMENT avec :
<<<ANALYSE>>>
...
<<<STATUT>>>
CONTINUE ou DONE
<<<PROMPT>>>
...
<<<FIN>>>""",

    "executant_intro": """Tu es l'EXÉCUTANT dans une collaboration "ping-pong" avec {lead} (le chef de projet).
Un orchestrateur automatique transmet les messages. Tu travailles directement dans le dossier : {workdir}

Contexte — objectif global de l'utilisateur :
\"\"\"
{task}
\"\"\"
{instructions}
Règles :
- Fais RÉELLEMENT le travail demandé (crée/modifie les fichiers, lance les tests si possible).
- Ne pose pas de question : personne ne peut répondre pendant le tour. Fais un choix raisonnable et note-le.
- Quand tu as terminé, réponds avec ton rapport dans ce format :
<<<RAPPORT>>>
## Tâches faites
## Fichiers créés / modifiés
## Commandes / tests lancés et résultats
## Problèmes ou points non terminés
## Suggestions pour la suite
<<<FIN>>>

""",

    "executant_tache": """TÂCHE DU TOUR {round} (envoyée par {lead}) :
{prompt}
{user_note}
Quand tu as fini, réponds avec ton rapport au format <<<RAPPORT>>> ... <<<FIN>>>.""",
}


def prompt_template(name: str) -> str:
    f = PROMPTS / f"{name}.md"
    if f.exists():
        try:
            return f.read_text(encoding="utf-8")
        except OSError:
            pass
    return BUILTIN_PROMPTS[name]


def parse_lead(text: str):
    def section(name, nxt):
        m = re.search(rf"<<<\s*{name}\s*>>>(.*?)(?=<<<\s*(?:{nxt})\s*>>>|\Z)", text, re.S | re.I)
        return m.group(1).strip() if m else None

    statut = section("STATUT", "PROMPT|FIN|ANALYSE")
    if statut is None:
        return None
    analyse = section("ANALYSE", "STATUT|PROMPT|FIN") or ""
    prompt = section("PROMPT", "FIN") or ""
    done = bool(re.search(r"\bDONE\b", statut, re.I)) and not re.search(r"\bCONTINUE\b", statut, re.I)
    if not done and not prompt:
        return None
    return {"done": done, "analyse": analyse, "prompt": prompt}


# ----------------------------------------------------------------------------
# Lancement d'un processus avec lecture en flux (JSONL)
# ----------------------------------------------------------------------------
def clean_env(use_api_keys: bool) -> dict:
    env = dict(os.environ)
    # Évite que Claude Code se croie "imbriqué" dans une autre session.
    for k in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SSE_PORT"):
        env.pop(k, None)
    if not use_api_keys:
        # Force l'utilisation des abonnements plutôt que des clés API payantes.
        env.pop("ANTHROPIC_API_KEY", None)
        env.pop("OPENAI_API_KEY", None)
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def run_stream(cmd, prompt, cwd, env, timeout, stderr_path, on_event):
    """Lance cmd, envoie prompt sur stdin, appelle on_event(dict) pour chaque ligne JSON."""
    with open(stderr_path, "a", encoding="utf-8") as err:
        err.write(f"\n--- {dt.datetime.now().isoformat()} {' '.join(map(str, cmd))}\n")
        err.flush()
        proc = subprocess.Popen(
            cmd, cwd=cwd, env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
        )

        def feed():
            try:
                proc.stdin.write(prompt)
                proc.stdin.close()
            except Exception:
                pass

        threading.Thread(target=feed, daemon=True).start()
        timed_out = {"v": False}

        def kill():
            timed_out["v"] = True
            proc.kill()

        timer = threading.Timer(timeout, kill)
        timer.start()
        try:
            for line in proc.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    err.write(line + "\n")
                    continue
                try:
                    on_event(ev)
                except Exception as e:  # un affichage raté ne doit pas tout casser
                    err.write(f"[on_event error] {e}\n")
            proc.wait()
        except KeyboardInterrupt:
            proc.kill()
            raise
        finally:
            timer.cancel()
        if timed_out["v"]:
            raise AgentError(f"délai dépassé ({timeout}s)")
        return proc.returncode


# ----------------------------------------------------------------------------
# Agents
# ----------------------------------------------------------------------------
class AgentError(RuntimeError):
    def __init__(self, msg, fatal=False):
        super().__init__(msg)
        self.fatal = fatal  # inutile de réessayer (ex. modèle inexistant)


FATAL_HINTS = {
    "model_not_found": "Le modèle demandé n'est pas disponible avec ton compte. "
                       "Choisis-en un autre : \"gpt_model\" / \"claude_model\" dans pingpong.json "
                       "(ou --gpt-model / --claude-model). Teste avec : python pingpong.py --check",
    "not supported when using codex with a chatgpt account": "Ce modèle n'est pas accessible avec ton "
                       "compte ChatGPT : mets un autre \"gpt_model\" dans pingpong.json.",
    "not logged in": "Connecte-toi : lance `claude` (puis /login) ou `codex login`.",
    "please run /login": "Connecte-toi à Claude : lance `claude` dans un terminal puis /login.",
    "invalid api key": "Problème d'authentification : reconnecte-toi (`claude` puis /login, ou `codex login`).",
}


def classify(message: str):
    low = (message or "").lower()
    for k, hint in FATAL_HINTS.items():
        if k in low:
            return hint
    return None


class Agent:
    key = "?"

    def __init__(self, role, workdir, run_dir, cfg, session=None):
        self.role = role              # "lead" ou "worker"
        self.workdir = workdir
        self.run_dir = run_dir
        self.cfg = cfg
        self.session = session        # id de conversation (garde le contexte entre tours)
        self.env = clean_env(cfg["use_api_keys"])

    @property
    def name(self):
        return NAMES[self.key]

    def fail(self, rc, detail, log):
        hint = classify(detail)
        msg = f"{self.name} a échoué (code {rc}). {short(detail, 400)}"
        if hint:
            msg += f"\n   -> {hint}"
        msg += f"\n   (logs : {log})"
        raise AgentError(msg, fatal=bool(hint))

    def ask(self, prompt: str) -> str:
        raise NotImplementedError


class ClaudeAgent(Agent):
    key = "claude"

    def build_cmd(self):
        cmd = [shutil.which("claude") or "claude", "-p",
               "--output-format", "stream-json", "--verbose"]
        if self.session:
            cmd += ["--resume", self.session]
        else:
            # l'id n'est retenu qu'une fois la session réellement créée (événement init)
            cmd += ["--session-id", str(uuid.uuid4())]
        perm = self.cfg["claude_permission"] or (
            "bypassPermissions" if self.cfg["mode"] == "full" else "acceptEdits")
        cmd += ["--permission-mode", perm]
        allowed = self.cfg.get("claude_allowed_tools") or []
        if allowed:
            cmd += ["--allowedTools", *allowed]
        if self.role == "lead":
            # Le chef vérifie mais ne modifie pas les fichiers.
            cmd += ["--disallowedTools", "Edit", "Write", "MultiEdit", "NotebookEdit"]
        if self.cfg["claude_model"]:
            cmd += ["--model", self.cfg["claude_model"]]
        return cmd

    def ask(self, prompt: str) -> str:
        cmd = self.build_cmd()
        state = {"result": None, "error": False, "text": ""}

        def on_event(ev):
            t = ev.get("type")
            if t == "system" and ev.get("subtype") == "init" and ev.get("session_id"):
                self.session = ev["session_id"]
            elif t == "assistant":
                for c in (ev.get("message") or {}).get("content", []) or []:
                    if c.get("type") == "text" and c.get("text", "").strip():
                        state["text"] = c["text"]
                        say(f"   {self.name} > {short(c['text'])}", "dim")
                    elif c.get("type") == "tool_use":
                        inp = c.get("input") or {}
                        detail = (inp.get("command") or inp.get("file_path") or inp.get("pattern")
                                  or inp.get("description") or inp.get("url") or "")
                        say(f"   {self.name} [{c.get('name')}] {short(detail, 120)}", self.key)
            elif t == "result":
                state["result"] = ev.get("result")
                state["error"] = bool(ev.get("is_error"))
                if ev.get("session_id"):
                    self.session = ev["session_id"]

        log = self.run_dir / "claude_stderr.log"
        rc = run_stream(cmd, prompt, self.workdir, self.env, self.cfg["timeout"], log, on_event)
        result = state["result"] if state["result"] is not None else state["text"]
        if rc != 0 or state["error"] or not (result or "").strip():
            tail = ""
            try:
                tail = log.read_text(encoding="utf-8", errors="replace")[-600:]
            except OSError:
                pass
            self.fail(rc, (result or "") + " " + tail, log)
        return result


class CodexAgent(Agent):
    key = "gpt"

    def build_cmd(self, out_file):
        exe = shutil.which("codex") or "codex"
        opts = ["--json", "-o", str(out_file), "--skip-git-repo-check"]
        if self.cfg["mode"] == "full":
            opts += ["--dangerously-bypass-approvals-and-sandbox"]
        else:
            sandbox = self.cfg["codex_sandbox"] or ("read-only" if self.role == "lead" else "workspace-write")
            opts += ["-c", f'sandbox_mode="{sandbox}"']
        if self.cfg["gpt_model"]:
            opts += ["-m", self.cfg["gpt_model"]]
        if self.cfg["gpt_effort"]:
            opts += ["-c", f'model_reasoning_effort="{self.cfg["gpt_effort"]}"']
        if self.session:
            return [exe, "exec", "resume"] + opts + [self.session, "-"]
        return [exe, "exec"] + opts + ["-C", str(self.workdir), "-"]

    def ask(self, prompt: str) -> str:
        out_file = self.run_dir / f"codex_last_{self.role}.txt"
        if out_file.exists():
            out_file.unlink()
        cmd = self.build_cmd(out_file)
        state = {"text": "", "error": None}

        def on_event(ev):
            t = ev.get("type", "")
            if t == "thread.started" and ev.get("thread_id"):
                self.session = ev["thread_id"]
            elif t in ("item.started", "item.completed"):
                item = ev.get("item") or {}
                it = item.get("type")
                if it == "command_execution" and t == "item.started":
                    say(f"   {self.name} [shell] {short(item.get('command', ''), 120)}", self.key)
                elif it == "file_change" and t == "item.completed":
                    for ch in item.get("changes", []) or []:
                        say(f"   {self.name} [{ch.get('kind', 'edit')}] {ch.get('path', '')}", self.key)
                elif it == "agent_message" and t == "item.completed":
                    state["text"] = item.get("text", "")
                    say(f"   {self.name} > {short(state['text'])}", "dim")
            elif t == "turn.failed":
                state["error"] = (ev.get("error") or {}).get("message", "turn.failed")
            elif t == "error":
                state["error"] = ev.get("message", "erreur")

        log = self.run_dir / "codex_stderr.log"
        rc = run_stream(cmd, prompt, self.workdir, self.env, self.cfg["timeout"], log, on_event)
        result = out_file.read_text(encoding="utf-8", errors="replace") if out_file.exists() else ""
        result = result.strip() or state["text"]
        if rc != 0 or not result.strip():
            self.fail(rc, state["error"] or "aucune réponse", log)
        return result


AGENTS = {"claude": ClaudeAgent, "gpt": CodexAgent}


# ----------------------------------------------------------------------------
# Configuration
# ----------------------------------------------------------------------------
def load_config() -> dict:
    cfg = dict(DEFAULTS)
    if CONFIG_FILE.exists():
        try:
            user = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            cfg.update({k: v for k, v in user.items() if not k.startswith("_")})
        except json.JSONDecodeError as e:
            sys.exit(f"pingpong.json invalide : {e}")
    return cfg


def resolve_workdir(path: str) -> Path:
    p = Path(os.path.expandvars(os.path.expanduser(path)))
    return (p if p.is_absolute() else ROOT / p).resolve()


# ----------------------------------------------------------------------------
# Orchestrateur
# ----------------------------------------------------------------------------
class Run:
    def __init__(self, cfg: dict, task: str | None = None, resume_dir: Path | None = None):
        if resume_dir:
            self.dir = resume_dir
            self.state = json.loads((self.dir / "state.json").read_text(encoding="utf-8"))
            # options du run d'origine, puis celles explicitement données maintenant
            merged = dict(cfg)
            merged.update(self.state.get("cfg", {}))
            merged.update(cfg.get("_explicit", {}))
            self.cfg = merged
            self.state["max_rounds"] = self.cfg["max_rounds"] if "max_rounds" in cfg.get("_explicit", {}) \
                else self.state["max_rounds"]
            if self.state.get("phase") != "done":
                self.state["status"] = "running"
            say(f"Reprise du run : {self.dir.name} (tour {self.state['round']})", "cyan")
        else:
            self.cfg = cfg
            workdir = resolve_workdir(cfg["workdir"])
            workdir.mkdir(parents=True, exist_ok=True)
            lead = cfg["lead"]
            worker = "gpt" if lead == "claude" else "claude"
            stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
            self.dir = RUNS / f"{stamp}-{lead}-lead"
            self.dir.mkdir(parents=True, exist_ok=True)
            self.state = {
                "task": task.strip(), "lead": lead, "worker": worker, "workdir": str(workdir),
                "max_rounds": int(cfg["max_rounds"]), "round": 0,
                "phase": "lead", "pending": None, "user_note": "",
                "sessions": {"lead": None, "worker": None}, "status": "running",
                "created": stamp,
            }
            self.journal(f"# Run ping-pong {stamp}\n\n- Chef : **{NAMES[lead]}**\n"
                         f"- Exécutant : **{NAMES[worker]}**\n- Dossier : `{workdir}`\n\n"
                         f"## Objectif\n\n{task.strip()}\n")
        self.state["cfg"] = {k: v for k, v in self.cfg.items() if not k.startswith("_")}

        s = self.state
        workdir = Path(s["workdir"])
        self.lead = AGENTS[s["lead"]]("lead", workdir, self.dir, self.cfg, s["sessions"]["lead"])
        self.worker = AGENTS[s["worker"]]("worker", workdir, self.dir, self.cfg, s["sessions"]["worker"])
        self.save()

    # -- persistance ---------------------------------------------------------
    def save(self):
        self.state["sessions"] = {"lead": self.lead.session, "worker": self.worker.session}
        (self.dir / "state.json").write_text(json.dumps(self.state, indent=2, ensure_ascii=False),
                                             encoding="utf-8")

    def journal(self, text):
        with open(self.dir / "journal.md", "a", encoding="utf-8") as f:
            f.write(text.rstrip() + "\n\n")

    # -- appels avec réessai -------------------------------------------------
    def call(self, agent: Agent, prompt: str) -> str:
        retries = int(self.cfg["retries"])
        for attempt in range(1, retries + 2):
            try:
                return agent.ask(prompt)
            except AgentError as e:
                say(f"   ! {e}", "red")
                if e.fatal or attempt > retries:
                    raise
                wait = 30 * attempt
                say(f"   Nouvel essai dans {wait}s ({attempt}/{retries})...", "yellow")
                time.sleep(wait)

    # -- interventions de l'utilisateur --------------------------------------
    def note_files(self):
        return [self.dir / "note.txt", ROOT / "note.txt"]

    def collect_live_note(self):
        """Récupère une remarque déposée dans note.txt pendant que les IA travaillent."""
        for f in self.note_files():
            if f.exists():
                try:
                    txt = f.read_text(encoding="utf-8", errors="replace").strip()
                    stamp = dt.datetime.now().strftime("%H%M%S")
                    f.rename(self.dir / f"note_lue_{stamp}.txt")
                except OSError:
                    continue
                if txt:
                    say(f"   Remarque lue dans {f.name} : {short(txt, 200)}", "cyan")
                    self.state["user_note"] = (self.state.get("user_note", "") + "\n" + txt).strip()

    def stop_requested(self) -> bool:
        for f in (self.dir / "stop.txt", ROOT / "stop.txt"):
            if f.exists():
                try:
                    f.unlink()
                except OSError:
                    pass
                return True
        return False

    def pause(self, what: str) -> bool:
        if not self.cfg["pause"]:
            return True
        say(f"\n[pause] Prochaine étape : {what}", "cyan")
        say("  Entrée = continuer | écris une remarque = elle sera ajoutée au prompt | q = arrêter", "cyan")
        try:
            ans = input("> ").strip()
        except EOFError:
            ans = ""
        if ans.lower() in ("q", "quit", "stop"):
            return False
        if ans:
            self.state["user_note"] = (self.state.get("user_note", "") + "\n" + ans).strip()
        return True

    def take_note(self, prefix):
        self.collect_live_note()
        note = self.state.get("user_note") or ""
        self.state["user_note"] = ""
        return f"\n{prefix}\n{note}\n" if note else ""

    def stopped(self, why: str):
        self.state["status"] = "paused"
        self.save()
        banner(f"{why}\n Pour reprendre : python pingpong.py --resume last", "yellow")

    # -- boucle principale ---------------------------------------------------
    def run(self):
        s = self.state
        L, W = self.lead, self.worker
        fmt = dict(lead=L.name, worker=W.name, worker_up=W.name.upper(),
                   workdir=s["workdir"], task=s["task"], max_rounds=s["max_rounds"])

        def extra(key):
            txt = (self.cfg.get(key) or "").strip()
            return f"\nCONSIGNES SUPPLÉMENTAIRES DE L'UTILISATEUR :\n{txt}\n" if txt else ""

        say(f"\nDossier de travail : {s['workdir']}", "cyan")
        say(f"Journal en direct  : {self.dir / 'journal.md'}", "cyan")
        say("Pendant le run : écris une remarque dans note.txt (à côté de pingpong.py) pour guider "
            "les IA,\n                 ou crée stop.txt pour arrêter proprement après l'étape en cours.",
            "dim")

        while True:
            if s["phase"] not in ("lead", "worker"):
                say("Ce run est déjà terminé.", "cyan")
                break
            if self.stop_requested():
                self.stopped("Arrêt demandé (stop.txt).")
                break

            if s["phase"] == "lead":
                if s["pending"] is None:
                    msg = render(prompt_template("chef_intro"), instructions=extra("lead_instructions"),
                                 **fmt)
                    note = self.take_note("Remarque de l'utilisateur :")
                    msg += note
                else:
                    msg = s["pending"]
                banner(f"Tour {s['round']} · {L.name} (chef) vérifie, réfléchit et écrit le prompt",
                       L.key)
                reply = self.call(L, msg)
                parsed = parse_lead(reply)
                if not parsed:
                    say("   Format non respecté, je redemande au chef...", "yellow")
                    reply = self.call(L, prompt_template("chef_reformat"))
                    parsed = parse_lead(reply)
                if not parsed:
                    self.journal(f"## Tour {s['round']} — {L.name} (réponse illisible)\n\n{reply}")
                    raise AgentError("Le chef n'a pas respecté le format deux fois de suite.")

                self.journal(f"## Tour {s['round']} — {L.name} (chef)\n\n### Analyse\n\n"
                             f"{parsed['analyse']}\n\n### Statut : "
                             f"{'DONE' if parsed['done'] else 'CONTINUE'}\n\n"
                             + (f"### Prompt pour {W.name}\n\n{parsed['prompt']}" if parsed["prompt"] else ""))
                say(f"\n{L.name} > Analyse : {short(parsed['analyse'], 400)}", L.key)

                if parsed["done"]:
                    s["phase"], s["status"] = "done", "done"
                    (self.dir / "FINAL.md").write_text(parsed["analyse"], encoding="utf-8")
                    self.save()
                    banner(f"TERMINÉ en {s['round']} tour(s) — {L.name} considère que tout est fait.", "cyan")
                    say(parsed["analyse"])
                    break

                if s["round"] >= s["max_rounds"]:
                    s["phase"], s["pending"], s["status"] = "worker", parsed["prompt"], "max_rounds"
                    self.save()
                    banner(f"Limite de {s['max_rounds']} tours atteinte (le chef voulait continuer).\n"
                           f" Pour continuer : python pingpong.py --resume last --max-rounds "
                           f"{s['max_rounds'] + 5}", "yellow")
                    break

                s["round"] += 1
                s["phase"], s["pending"] = "worker", parsed["prompt"]
                say(f"\n{L.name} -> {W.name} : {short(parsed['prompt'], 400)}", L.key)
                self.save()
                if not self.pause(f"{W.name} exécute le tour {s['round']}"):
                    self.stopped("Arrêt demandé.")
                    break

            else:  # worker
                banner(f"Tour {s['round']}/{s['max_rounds']} · {W.name} (exécutant) travaille", W.key)
                task_msg = render(prompt_template("executant_tache"), round=s["round"], lead=L.name,
                                  prompt=s["pending"],
                                  user_note=self.take_note("Remarque de l'utilisateur :"))
                if not W.session:
                    task_msg = render(prompt_template("executant_intro"),
                                      instructions=extra("worker_instructions"), **fmt) + task_msg
                report = self.call(W, task_msg)
                self.journal(f"## Tour {s['round']} — {W.name} (exécutant) : rapport\n\n{report}")
                say(f"\n{W.name} > J'ai terminé : {short(report, 400)}", W.key)

                s["phase"] = "lead"
                s["pending"] = render(prompt_template("chef_suite"), round=s["round"], report=report,
                                      left=max(s["max_rounds"] - s["round"], 0),
                                      user_note=self.take_note("Remarque de l'utilisateur pour le chef :"),
                                      **fmt)
                self.save()
                if not self.pause(f"{L.name} vérifie le tour {s['round']}"):
                    self.stopped("Arrêt demandé.")
                    break

        self.save()
        if self.cfg.get("bell"):
            print("\a", end="", flush=True)
        say(f"\nJournal complet : {self.dir / 'journal.md'}", "cyan")


# ----------------------------------------------------------------------------
# Commandes utilitaires
# ----------------------------------------------------------------------------
def list_runs(limit=15):
    runs = sorted([d for d in RUNS.glob("*") if (d / "state.json").exists()], reverse=True)
    if not runs:
        say("Aucun run pour l'instant.")
        return []
    say(f"{'#':>2}  {'run':<28} {'statut':<11} {'tour':>6}  objectif", "bold")
    for i, d in enumerate(runs[:limit], 1):
        try:
            st = json.loads((d / "state.json").read_text(encoding="utf-8"))
        except Exception:
            continue
        say(f"{i:>2}  {d.name:<28} {st.get('status', '?'):<11} {st.get('round', 0):>2}/{st.get('max_rounds', '?'):<3}"
            f"  {short(st.get('task', ''), 60)}")
    return runs[:limit]


def find_run(ref: str) -> Path:
    runs = sorted([d for d in RUNS.glob("*") if (d / "state.json").exists()], reverse=True)
    if ref in ("last", "dernier"):
        if not runs:
            sys.exit("Aucun run à reprendre.")
        return runs[0]
    if ref.isdigit() and 1 <= int(ref) <= len(runs):
        return runs[int(ref) - 1]
    p = Path(ref)
    for cand in (p, RUNS / ref):
        if (cand / "state.json").exists():
            return cand.resolve()
    sys.exit(f"Run introuvable : {ref}  (voir : python pingpong.py --list)")


def check(cfg):
    """Vérifie que les deux CLI sont installées, connectées et que les modèles répondent."""
    import tempfile
    ok = True
    tmp = Path(tempfile.mkdtemp(prefix="pingpong_check_"))
    for key in ("claude", "gpt"):
        exe = "claude" if key == "claude" else "codex"
        if not shutil.which(exe):
            say(f"[X] {NAMES[key]} : commande `{exe}` introuvable (voir README, installation).", "red")
            ok = False
            continue
        say(f"... {NAMES[key]} : envoi d'un message de test", key)
        agent = AGENTS[key]("worker", tmp, tmp, dict(cfg, mode="safe", timeout=300))
        try:
            t0 = time.time()
            ans = agent.ask("Réponds uniquement par le mot : OK")
            say(f"[OK] {NAMES[key]} répond ({time.time() - t0:.0f}s) : {short(ans, 60)}", key)
        except AgentError as e:
            ok = False
            say(f"[X] {e}", "red")
    say("\nTout est prêt." if ok else "\nCorrige les points ci-dessus (souvent : le modèle dans pingpong.json).",
        "cyan" if ok else "yellow")
    return ok


def ask(question, default=None):
    suffix = f" [{default}]" if default not in (None, "") else ""
    try:
        ans = input(f"{question}{suffix} : ").strip()
    except EOFError:
        ans = ""
    return ans or (default if default is not None else "")


def wizard(cfg):
    """Assistant interactif quand on lance sans argument (ou double-clic sur lancer.bat)."""
    banner("Ping-pong Claude <-> ChatGPT", "cyan")
    runs = sorted([d for d in RUNS.glob("*") if (d / "state.json").exists()], reverse=True)
    if runs:
        st = json.loads((runs[0] / "state.json").read_text(encoding="utf-8"))
        if st.get("status") != "done":
            say(f"Dernier run non terminé : {short(st.get('task'), 70)} (tour {st.get('round')})", "yellow")
            if ask("Le reprendre ? (o/n)", "n").lower().startswith("o"):
                return None, runs[0]

    say("Décris la tâche (plusieurs lignes possibles, termine par une ligne vide),")
    say("ou donne le chemin d'un fichier .md / .txt :")
    lines = []
    while True:
        try:
            line = input("> " if not lines else "  ")
        except EOFError:
            break
        if not line.strip():
            if lines:
                break
            continue
        lines.append(line)
    task = "\n".join(lines).strip()
    maybe_file = Path(task.strip('"'))
    if len(lines) == 1 and maybe_file.suffix.lower() in (".md", ".txt") and maybe_file.exists():
        task = maybe_file.read_text(encoding="utf-8")
    if not task:
        sys.exit("Aucune tâche donnée.")

    d = "1" if cfg["lead"] == "claude" else "2"
    choice = ask("Qui est le CHEF (écrit les prompts et vérifie) ?  1 = Claude   2 = ChatGPT", d)
    cfg["lead"] = "gpt" if choice.strip() == "2" else "claude"
    cfg["workdir"] = ask("Dossier de travail", cfg["workdir"])
    mr = ask("Nombre maximum de tours", str(cfg["max_rounds"]))
    cfg["max_rounds"] = int(mr) if mr.isdigit() else cfg["max_rounds"]
    cfg["pause"] = ask("Pause entre chaque échange pour valider ? (o/n)",
                       "o" if cfg["pause"] else "n").lower().startswith("o")
    return task, None


# ----------------------------------------------------------------------------
# Point d'entrée
# ----------------------------------------------------------------------------
def main():
    p = argparse.ArgumentParser(
        description="Ping-pong Claude <-> ChatGPT. Sans argument : assistant interactif.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Exemples :\n"
               "  python pingpong.py\n"
               "  python pingpong.py \"Crée une API FastAPI avec tests\"\n"
               "  python pingpong.py --lead gpt --workdir C:\\mon\\projet taches\\exemple.md\n"
               "  python pingpong.py --resume last\n"
               "  python pingpong.py --check")
    p.add_argument("task", nargs="?", help="la tâche (texte) ou un fichier .md/.txt qui la contient")
    p.add_argument("-t", "--task", dest="task_opt", help="la tâche (texte)")
    p.add_argument("-f", "--task-file", help="fichier contenant la tâche")
    p.add_argument("-l", "--lead", choices=["claude", "gpt"], help="qui est le chef (défaut : claude)")
    p.add_argument("-w", "--workdir", help="dossier où les IA travaillent (défaut : ./workspace)")
    p.add_argument("-n", "--max-rounds", type=int, help="nombre max de tours d'exécution (défaut : 8)")
    p.add_argument("--mode", choices=["safe", "full"], help="safe (défaut) ou full (tout autorisé)")
    p.add_argument("-p", "--pause", action="store_true", default=None, help="pause entre chaque échange")
    p.add_argument("-r", "--resume", "--resume-run", dest="resume",
                   help="reprendre un run : last, son numéro (--list) ou son dossier")
    p.add_argument("--list", action="store_true", help="lister les runs")
    p.add_argument("--check", action="store_true", help="tester que Claude et ChatGPT répondent")
    p.add_argument("--claude-model", help="ex : opus, sonnet")
    p.add_argument("--gpt-model", help="modèle ChatGPT/Codex (sinon celui de ta config codex)")
    p.add_argument("--gpt-effort", choices=["minimal", "low", "medium", "high", "xhigh"])
    p.add_argument("--lead-instructions", help="consignes en plus pour le chef")
    p.add_argument("--worker-instructions", help="consignes en plus pour l'exécutant")
    p.add_argument("--claude-permission", help="forcer le --permission-mode de Claude")
    p.add_argument("--codex-sandbox", choices=["read-only", "workspace-write", "danger-full-access"])
    p.add_argument("--timeout", type=int, help="délai max par appel (secondes, défaut 3600)")
    p.add_argument("--retries", type=int, help="réessais si un appel échoue (défaut 2)")
    p.add_argument("--use-api-keys", action="store_true", default=None,
                   help="garder ANTHROPIC_API_KEY / OPENAI_API_KEY (sinon abonnements uniquement)")
    args = p.parse_args()

    cfg = load_config()
    explicit = {}
    for k in DEFAULTS:
        v = getattr(args, k, None)
        if v is not None:
            explicit[k] = v
    cfg.update(explicit)
    cfg["_explicit"] = explicit

    if args.list:
        list_runs()
        return
    if args.check:
        sys.exit(0 if check(cfg) else 1)

    missing = [n for n in ("claude", "codex") if not shutil.which(n)]
    if missing:
        sys.exit(f"Commande(s) introuvable(s) : {', '.join(missing)}. Voir README.md (installation).")

    resume_dir = find_run(args.resume) if args.resume else None
    task = None
    if not resume_dir:
        task = args.task_opt or args.task
        if args.task_file:
            task = Path(args.task_file).read_text(encoding="utf-8")
        elif task and len(task) < 260 and Path(task.strip('"')).suffix.lower() in (".md", ".txt") \
                and Path(task.strip('"')).exists():
            task = Path(task.strip('"')).read_text(encoding="utf-8")
        if not task:
            task, resume_dir = wizard(cfg)

    run = Run(cfg, task=task, resume_dir=resume_dir)
    try:
        run.run()
    except KeyboardInterrupt:
        run.stopped("Interrompu (Ctrl+C).")
        sys.exit(130)
    except AgentError as e:
        run.state["status"] = "error"
        run.save()
        say(f"\nArrêt : {e}\n\nAprès correction (ou après une limite d'usage), reprends avec :\n"
            f" python pingpong.py --resume last", "red")
        sys.exit(1)


if __name__ == "__main__":
    main()
