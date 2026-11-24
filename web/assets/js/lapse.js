// Lapse links as rows, one link per row, checked as they are pasted. The hidden textarea is what gets posted.
// On a re-ship the links already shipped sit inside "Earlier links"; a new row is always open below them.
// A link in the right format is then looked up on Lapse (through our server): the row shows its real recorded
// minutes, or that Lapse can't find it. The server checks again on Ship.
const LAPSE = /^https:\/\/lapse\.hackclub\.com\/timelapse\/[A-Za-z0-9_-]{1,64}\/?(?:[?#]\S*)?$/;

const lapseBox = document.querySelector("[data-lapse]");
const lapseValue = lapseBox.querySelector("[data-lapse-value]");
const earlier = lapseBox.querySelector("[data-lapse-earlier]");
const savedRows = lapseBox.querySelector("[data-lapse-saved]");
const newRows = lapseBox.querySelector("[data-lapse-new]");
const rowTemplate = lapseBox.querySelector("template[data-lapse-row]");
const addButton = lapseBox.querySelector("[data-lapse-add]");

function lapseRows() {
  return [...lapseBox.querySelectorAll("[data-row] input")];
}

function syncLapse() {
  lapseValue.value = lapseRows().map((input) => input.value.trim()).filter(Boolean).join("\n");
  const count = savedRows.children.length;
  lapseBox.querySelector("[data-lapse-count]").textContent = count;
  earlier.hidden = count === 0;
  newRows.lastElementChild?.querySelector("[data-line]").append(addButton);  // Add link sits on the last row
}

function checkLapse(input) {
  const bad = input.value.trim() !== "" && !LAPSE.test(input.value.trim());
  input.parentElement.classList.toggle("input-error", bad);
  input.closest("[data-row]").querySelector("[data-bad]").classList.toggle("hidden", !bad);
  input.setCustomValidity(bad ? "Not a Lapse timelapse link." : "");
  return !bad && input.value.trim() !== "";
}

function showFound(row, answer) {
  const minutes = row.querySelector("[data-minutes]");
  minutes.textContent = answer?.status === "ok" ? `${answer.minutes} min` : "";
  minutes.classList.toggle("hidden", answer?.status !== "ok");
  row.querySelector("[data-missing]").classList.toggle("hidden", answer?.status !== "not_found");
  row.querySelector("[data-theirs]").classList.toggle("hidden", !(answer?.status === "ok" && !answer.mine));
  if (answer?.status === "not_found" && savedRows.contains(row)) earlier.open = true;
}

async function lookUp(input) {
  const row = input.closest("[data-row]");
  const link = input.value.trim();
  if (row.dataset.asked === link) return;  // a paste, then leaving the box: asked once
  row.dataset.asked = link;
  showFound(row, null);
  if (!checkLapse(input)) return;
  const response = await fetch(`${lapseBox.dataset.check}?link=${encodeURIComponent(link)}`, { headers: { Accept: "application/json" } }).catch(() => null);
  const answer = response?.ok ? await response.json().catch(() => null) : null;  // Lapse down or too many asks: say nothing
  if (input.value.trim() === link) showFound(row, answer);
}

function addLapseRow(box, link = "") {
  const row = rowTemplate.content.firstElementChild.cloneNode(true);
  const input = row.querySelector("input");
  input.value = link;
  input.addEventListener("input", (event) => {
    syncLapse();
    if (event.inputType === "insertFromPaste") return lookUp(input);
    delete row.dataset.asked;
    showFound(row, null);
    if (input.parentElement.classList.contains("input-error")) checkLapse(input);
  });
  input.addEventListener("change", () => lookUp(input));
  input.addEventListener("invalid", () => { if (box === savedRows) earlier.open = true; });
  input.addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    event.preventDefault();  // Enter starts the next row instead of shipping
    if (input.value.trim()) addLapseRow(newRows).focus();
  });
  row.querySelector("[data-remove]").addEventListener("click", () => {
    if (box === newRows && newRows.children.length === 1) {
      input.value = "";
      lookUp(input);
    } else row.remove();
    syncLapse();
  });
  box.append(row);
  syncLapse();
  return input;
}

const shipped = new Set(JSON.parse(document.getElementById("lapse-saved")?.textContent || "[]"));
for (const link of lapseValue.value.split(/\s+/).filter(Boolean)) {
  lookUp(addLapseRow(shipped.has(link) ? savedRows : newRows, link));
}
addLapseRow(newRows);
addButton.addEventListener("click", () => addLapseRow(newRows).focus());
addButton.hidden = false;
lapseValue.hidden = true;
lapseBox.querySelector("[data-lapse-ui]").hidden = false;
syncLapse();
