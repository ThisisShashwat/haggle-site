// Live predictions on a ship's page: send the form or a CSV, then poll until a fresh machine has run the model.
(() => {
  const section = document.getElementById("tryout");
  if (!section) return;
  const examples = JSON.parse(document.getElementById("tryout-examples").textContent);
  const forms = section.querySelectorAll("[data-tryout]");
  const pick = section.querySelector("[data-example]");
  const result = section.querySelector("[data-result]");

  function fill(index) {
    const row = examples[index] || {};
    for (const input of forms[0].querySelectorAll("input[name^='col_']")) input.value = row[input.name.slice(4)] ?? "";
  }

  function say(text, tone = "", busy = false) {
    const line = document.createElement("p");
    line.className = `flex items-center gap-3 ${tone}`;
    if (busy) line.insertAdjacentHTML("afterbegin", '<span class="loading loading-spinner"></span>');
    line.append(text);
    result.replaceChildren(line);
  }

  function show(guesses) {
    const table = document.createElement("table");
    table.className = "table";
    table.insertAdjacentHTML("afterbegin", "<thead><tr><th>Project</th><th class='text-right'>Predicted hours</th></tr></thead>");
    const body = table.createTBody();
    for (const [project, hours] of guesses) {
      const row = body.insertRow();
      row.insertCell().textContent = project;
      const cell = row.insertCell();
      cell.className = "text-right font-bold tabular-nums";
      cell.textContent = hours.toLocaleString();
    }
    result.replaceChildren(table);
  }

  async function poll(url) {
    const trial = await fetch(url, { headers: { Accept: "application/json" } }).then((r) => r.json());
    if (trial.status === "done") return show(trial.guesses);
    if (trial.status === "failed") return say(trial.error, "text-error");
    say(trial.status === "running" ? "Running the model" : "Waiting for a machine", "text-base-content/70", true);
    await new Promise((done) => setTimeout(done, 2000));
    return poll(url);
  }

  async function send(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const buttons = section.querySelectorAll("button");
    buttons.forEach((b) => (b.disabled = true));
    say("Starting a machine", "text-base-content/70", true);
    try {
      const response = await fetch(section.dataset.url, {
        method: "POST", body: new FormData(form),
        headers: { "X-CSRFToken": form.querySelector("[name=csrfmiddlewaretoken]").value, Accept: "application/json" },
      });
      const answer = await response.json();
      if (!response.ok || answer.error) say(answer.error || "Something broke on our side. Try again.", "text-error");
      else await poll(answer.url);
    } catch {
      say("Something broke on our side. Try again.", "text-error");
    } finally {
      buttons.forEach((b) => (b.disabled = false));
    }
  }

  pick?.addEventListener("change", () => fill(pick.value));
  forms.forEach((form) => form.addEventListener("submit", send));
  fill(0);
})();
