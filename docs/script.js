"use strict";

const $ = (id) => document.getElementById(id);
const NAMES = { claude: "Claude", gpt: "ChatGPT" };
const HOME = { claude: 130, gpt: 870 };          // position de la balle devant chaque joueur
const TOP = 150, TABLE = 222;                    // hauteur de frappe, surface de la table
const calm = matchMedia("(prefers-reduced-motion: reduce)");

// Partie d'exemple : ce que chacun dit à chaque tour.
const ROUNDS = [
  { prompt: "Crée depenses.py : ajouter et lister des dépenses, enregistrées dans un fichier JSON.",
    report: "Fichier créé. L'ajout et la liste fonctionnent.",
    check: "J'ai lu le code. Il manque les filtres et les totaux." },
  { prompt: "Ajoute le filtre par mois et par catégorie, puis le total par catégorie.",
    report: "Filtres et totaux ajoutés, avec 3 tests.",
    check: "Les tests passent, mais un montant négatif est accepté." },
  { prompt: "Refuse les montants négatifs, ajoute le test et écris le README.",
    report: "C'est corrigé. 4 tests passent et le README est écrit.",
    check: "Tout est vérifié, il ne reste rien à ajouter." },
];

const settings = () => ({
  lead: document.querySelector("input[name=lead]:checked").value,
  rounds: Number($("rounds").value),
  pause: $("pause").checked,
  task: $("task").value,
});

/* ---------- Animation ---------- */
let game = 0;             // change à chaque partie : arrête l'ancienne
let resume = null;        // suite de la partie quand on attend « Continuer »
class Stopped extends Error {}

function animate(id, ms, draw) {
  return new Promise((ok, no) => {
    const start = performance.now();
    (function frame(now) {
      if (id !== game) return no(new Stopped());
      const t = Math.min(Math.max((now - start) / ms, 0), 1);
      draw(t);
      t < 1 ? requestAnimationFrame(frame) : ok();
    })(start);
  });
}

function ballAt(x, y) { $("ball").setAttribute("cx", x); $("ball").setAttribute("cy", y); }

function swing(side, t) {                        // t de 0 à 1 : élan puis frappe
  const angle = (t < .5 ? -16 * t * 2 : -16 + 30 * (t - .5) * 2) * (side === "claude" ? 1 : -1);
  const x = side === "claude" ? 62 : 938;
  $("pad-" + side).setAttribute("transform", `rotate(${t === 0 ? 0 : angle} ${x} 200)`);
}

// Le joueur réfléchit ou travaille : il fait rebondir la balle devant lui.
function hold(id, side, ms) {
  const bounces = Math.max(1, Math.round(ms / 620));
  return animate(id, ms, (t) => {
    const f = (t * bounces) % 1;
    ballAt(HOME[side], calm.matches ? TOP : TOP + (TABLE - TOP) * (1 - Math.abs(2 * f - 1)) ** 2);
  });
}

async function hit(id, from, to) {
  if (calm.matches) { ballAt(HOME[to], TOP); return; }
  await animate(id, 220, (t) => swing(from, t));
  await animate(id, 850, (t) => {
    const x = HOME[from] + (HOME[to] - HOME[from]) * t;
    const bounce = .74;
    let y;
    if (t < bounce) { const u = t / bounce; y = TOP + (TABLE - TOP) * u - 4 * 95 * u * (1 - u); }
    else y = TABLE - (TABLE - TOP) * Math.sin(((t - bounce) / (1 - bounce)) * Math.PI / 2);
    ballAt(x, y);
    swing(from, t < .3 ? 1 - t / .3 * .2333 : 0);
  });
}

/* ---------- Affichage ---------- */
function speak(side, title, text, done = false) {
  for (const s of ["claude", "gpt"]) $("say-" + s).classList.toggle("active", s === side);
  const box = $("say-" + side);
  box.firstElementChild.textContent = title;
  box.firstElementChild.className = done ? "done" : "";
  box.lastElementChild.textContent = text;
}

function score(n) {
  const card = $("score-now");
  if (card.textContent === String(n)) return;
  card.textContent = n;
  card.classList.remove("flip");
  void card.offsetWidth;                         // relance l'animation du feuillet
  card.classList.add("flip");
}

function reset() {
  game++;
  resume = null;
  const { lead, rounds } = settings();
  for (const s of ["claude", "gpt"]) {
    $("role-" + s).textContent = s === lead ? "chef" : "exécutant";
    $("say-" + s).firstElementChild.textContent = "";
    $("say-" + s).lastElementChild.textContent = "";
    swing(s, 0);
  }
  $("score-max").textContent = rounds;
  score(0);
  ballAt(HOME[lead], TOP);
  $("play").textContent = "Lancer l'échange";
}

function askToContinue(id) {
  $("play").textContent = "Continuer";
  return new Promise((ok, no) => {
    resume = () => {
      resume = null;
      if (id !== game) return no(new Stopped());
      $("play").textContent = "Arrêter";
      ok();
    };
  });
}

/* ---------- La partie ---------- */
async function play() {
  reset();
  const id = game;
  const { lead, rounds } = settings();
  const worker = lead === "claude" ? "gpt" : "claude";
  $("play").textContent = "Arrêter";
  try {
    for (let i = 0; i < ROUNDS.length; i++) {
      const r = ROUNDS[i];
      score(i + 1);
      speak(lead, `${NAMES[lead]} écrit le prompt`, r.prompt);
      await hold(id, lead, 2400);
      if (settings().pause) await askToContinue(id);
      await hit(id, lead, worker);

      speak(worker, `${NAMES[worker]} travaille`, "…");
      await hold(id, worker, 1900);
      speak(worker, `${NAMES[worker]} a terminé`, r.report);
      await hold(id, worker, 1900);
      if (settings().pause) await askToContinue(id);
      await hit(id, worker, lead);

      const last = i === ROUNDS.length - 1;
      speak(lead, last ? "DONE" : `${NAMES[lead]} vérifie`, r.check, last);
      if (last) break;
      await hold(id, lead, 2600);
      if (i + 1 >= rounds) {
        speak(lead, "Limite de tours atteinte",
              `${NAMES[lead]} voulait continuer. Reprends avec --resume last --max-rounds ${rounds + 5}.`);
        break;
      }
    }
    $("play").textContent = "Rejouer";
  } catch (e) {
    if (!(e instanceof Stopped)) throw e;
  }
}

/* ---------- La commande ---------- */
function command() {
  const { lead, rounds, pause, task } = settings();
  // Texte sûr entre guillemets doubles dans PowerShell (qui traite aussi “ ” „ comme des guillemets).
  const text = task.replace(/\s+/g, " ").trim().replace(/["“”„]/g, "'").replace(/[`$]/g, "`$&").replace(/\\+$/, "");
  const parts = ["python pingpong.py"];
  if (lead !== "claude") parts.push("--lead gpt");
  if (rounds !== 8) parts.push(`--max-rounds ${rounds}`);
  if (pause) parts.push("--pause");
  if (text) parts.push(`"${text}"`);
  return parts.join(" ");
}

function refresh() {
  $("rounds-out").textContent = $("rounds").value;
  $("cmd").textContent = command();
}

$("form").addEventListener("submit", (e) => e.preventDefault());
$("form").addEventListener("input", refresh);
$("form").addEventListener("change", (e) => {
  if (e.target.name === "lead" || e.target.id === "rounds") play();
});

$("play").addEventListener("click", () => {
  if (resume) resume();
  else if ($("play").textContent === "Arrêter") reset();
  else play();
});

$("copy").addEventListener("click", async () => {
  const btn = $("copy");
  try {
    await navigator.clipboard.writeText($("cmd").textContent);
    btn.textContent = "Commande copiée";
  } catch {
    getSelection().selectAllChildren($("cmd"));  // copie refusée : on sélectionne le texte
    btn.textContent = "Fais Ctrl+C";
  }
  setTimeout(() => { btn.textContent = "Copier la commande"; }, 2000);
});

refresh();
reset();
if (!calm.matches) play();
