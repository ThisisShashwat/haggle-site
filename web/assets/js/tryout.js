// Live predictions on a ship's page: send a CSV (chosen, the sample, or edited here), then poll until a fresh machine has run the model.
(() => {
  const section = document.getElementById("tryout");
  if (!section) return;
  const sample = JSON.parse(document.getElementById("tryout-sample").textContent);
  const limit = Number(section.dataset.rows);
  const bytes = Number(section.dataset.bytes);
  const $ = (name) => section.querySelector(`[data-${name}]`);
  const fieldset = section.querySelector("fieldset");
  const [form, result, editor, grid] = ["upload", "result", "editor", "grid"].map($);
  const file = form.elements.csv;
  const token = form.elements.csrfmiddlewaretoken.value;
  const broke = "Something broke on our side. Try again.";
  let columns = [];

  // CSV in and out, with quotes: "a, ""b""" is the text a, "b".
  function parseCsv(text) {
    const rows = [];
    let row = [], cell = "", quoted = false;
    for (let i = 0; i < text.length; i++) {
      const c = text[i];
      if (quoted) {
        if (c !== '"') cell += c;
        else if (text[i + 1] === '"') { cell += c; i++; }
        else quoted = false;
      } else if (c === '"' && cell === "") quoted = true;
      else if (c === ",") { row.push(cell); cell = ""; }
      else if (c === "\n" || c === "\r") {
        if (c === "\r" && text[i + 1] === "\n") i++;
        row.push(cell); rows.push(row); row = []; cell = "";
      } else cell += c;
    }
    row.push(cell); rows.push(row);
    return rows.filter((r) => r.length > 1 || r[0] !== "");
  }
  const quote = (value) => (/[",\r\n]/.test(value) ? `"${value.replaceAll('"', '""')}"` : value);
  const toCsv = (rows) => rows.map((row) => row.map(quote).join(",")).join("\n") + "\n";
  const csvBody = (text) => {
    const body = new FormData();
    body.append("csv", new Blob([text], { type: "text/csv" }), "rows.csv");
    return body;
  };

  // The status line, the results, and the polling.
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

  async function predict(body) {
    fieldset.disabled = true;
    say("Starting a machine", "text-base-content/70", true);
    try {
      const response = await fetch(section.dataset.url, {
        method: "POST", body, headers: { "X-CSRFToken": token, Accept: "application/json" },
      });
      const answer = await response.json();
      if (!response.ok || answer.error) say(answer.error || broke, "text-error");
      else await poll(answer.url);
    } catch {
      say(broke, "text-error");
    } finally {
      fieldset.disabled = false;
    }
  }

  // The editor: the CSV as a table of inputs. The header is fixed, every value can change.
  function update() {
    const count = grid.tBodies[0].rows.length;
    $("count").textContent = `${count} of ${limit} rows`;
    $("add").disabled = count >= limit;
  }

  const heading = (text = "") => Object.assign(document.createElement("th"), { textContent: text, className: "font-mono" });

  function addRow(values = []) {
    const row = grid.tBodies[0].insertRow();
    row.insertCell().append($("remove").content.cloneNode(true));
    columns.forEach((name, i) => {
      const input = Object.assign(document.createElement("input"), {
        className: "input input-xs input-ghost w-full min-w-28 rounded-none", maxLength: 100, value: (values[i] ?? "").replace(/[\r\n]+/g, " "),
      });
      input.ariaLabel = name;
      row.insertCell().append(input);
    });
    update();
  }

  function open(text, name) {
    editor.hidden = true;
    result.replaceChildren();
    const [head, ...rows] = parseCsv(text);
    if (!head) return say("That file is empty.", "text-error");
    if (rows.length > limit) return say(`Up to ${limit} rows at a time.`, "text-error");
    columns = head;
    grid.replaceChildren();
    grid.createTHead().insertRow().append(heading(), ...columns.map(heading));
    grid.createTBody();
    rows.forEach(addRow);
    $("name").textContent = name;
    editor.hidden = false;
    editor.scrollIntoView({ block: "nearest" });
  }

  const editedCsv = () => toCsv([columns, ...[...grid.tBodies[0].rows].map((row) => [...row.querySelectorAll("input")].map((input) => input.value))]);

  async function editFile() {
    const chosen = file.files[0];
    if (chosen.size > bytes) return say(`That file is bigger than ${bytes / 1000} KB.`, "text-error");
    open(await chosen.text(), chosen.name);
  }

  $("download").href = URL.createObjectURL(new Blob([sample], { type: "text/csv" }));
  file.addEventListener("change", () => ($("edit-file").hidden = !file.files.length));
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    predict(new FormData(form));
  });
  $("try-sample").addEventListener("click", () => predict(csvBody(sample)));
  $("edit-sample").addEventListener("click", () => open(sample, "sample.csv"));
  $("edit-file").addEventListener("click", editFile);
  $("predict").addEventListener("click", () => predict(csvBody(editedCsv())));
  $("add").addEventListener("click", () => addRow());
  $("close").addEventListener("click", () => (editor.hidden = true));
  grid.addEventListener("click", (event) => {
    event.target.closest("button")?.closest("tr").remove();
    update();
  });
})();
