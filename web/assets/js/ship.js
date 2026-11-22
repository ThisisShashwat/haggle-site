// A ship's playable page: guess a project's hours, then see the model's guess and the real answer.
(() => {
  const game = document.getElementById("game");
  if (!game) return;
  const projects = JSON.parse(document.getElementById("projects").textContent);
  const $ = (selector) => game.querySelector(selector);
  const input = $("[data-guess] input");
  let order, at, you, model;

  // How far off a guess is, the way the score sees it: 20 for a 10 hour project is as bad as 5.
  const off = (guess, truth) => Math.abs(Math.log1p(guess) - Math.log1p(truth));
  const hours = (h) => `${h < 10 ? h.toFixed(1) : Math.round(h).toLocaleString()} hrs`;
  const fact = (value) => ({ True: "Yes", False: "No", "": "-" }[value] ?? (isFinite(value) ? Number(value).toLocaleString() : value));

  function start() {
    order = projects.map((_, i) => i).sort(() => Math.random() - 0.5);
    at = you = model = 0;
    show();
  }

  function show() {
    const project = projects[order[at]];
    $("[data-facts]").replaceChildren(...project.facts.map(([label, value]) => {
      const cell = document.createElement("div");
      const dt = Object.assign(document.createElement("dt"), { className: "text-base-content/50", textContent: label });
      const dd = Object.assign(document.createElement("dd"), { className: "font-bold", textContent: fact(value) });
      cell.append(dt, dd);
      return cell;
    }));
    $("[data-progress]").textContent = `· project ${at + 1} of ${projects.length}`;
    $("[data-tally]").textContent = `You ${you} · Model ${model}`;
    $("[data-guess]").classList.remove("hidden");
    $("[data-reveal]").classList.add("hidden");
    input.value = "";
    input.focus({ preventScroll: true });
  }

  function reveal(event) {
    event.preventDefault();
    const project = projects[order[at]];
    const guess = Number(input.value);
    const mine = off(guess, project.truth), theirs = off(project.guess, project.truth);
    if (Math.abs(mine - theirs) > 1e-9) mine < theirs ? you++ : model++;
    $("[data-you]").textContent = hours(guess);
    $("[data-model-guess]").textContent = hours(project.guess);
    $("[data-truth]").textContent = hours(project.truth);
    $("[data-verdict]").textContent = Math.abs(mine - theirs) <= 1e-9 ? "A tie." : mine < theirs ? "You were closer." : "The model was closer.";
    $("[data-tally]").textContent = `You ${you} · Model ${model}`;
    const last = at === projects.length - 1;
    $("[data-next]").textContent = last ? "Play again" : "Next project";
    if (last) $("[data-verdict]").textContent += ` Final: you ${you}, the model ${model}.`;
    $("[data-guess]").classList.add("hidden");
    $("[data-reveal]").classList.remove("hidden");
  }

  $("[data-guess]").addEventListener("submit", reveal);
  $("[data-next]").addEventListener("click", () => (at === projects.length - 1 ? start() : (at++, show())));
  start();
})();
