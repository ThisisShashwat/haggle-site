// Lapse links as rows, one link per row, checked as they are pasted. The hidden textarea is what gets posted.
// On a re-ship the links already shipped sit inside "Earlier links"; a new row is always open below them.
const LAPSE = /^https:\/\/lapse\.hackclub\.com\/timelapse\/[A-Za-z0-9_-]{1,64}\/?(?:[?#]\S*)?$/;

const lapseBox = document.querySelector("[data-lapse]");
const lapseValue = lapseBox.querySelector("[data-lapse-value]");
const earlier = lapseBox.querySelector("[data-lapse-earlier]");
const savedRows = lapseBox.querySelector("[data-lapse-saved]");
const newRows = lapseBox.querySelector("[data-lapse-new]");
const rowTemplate = lapseBox.querySelector("template[data-lapse-row]");

function lapseRows() {
  return [...lapseBox.querySelectorAll("[data-row] input")];
}

function syncLapse() {
  lapseValue.value = lapseRows().map((input) => input.value.trim()).filter(Boolean).join("\n");
  const count = savedRows.children.length;
  lapseBox.querySelector("[data-lapse-count]").textContent = count;
  earlier.hidden = count === 0;
}

function checkLapse(input) {
  const bad = input.value.trim() !== "" && !LAPSE.test(input.value.trim());
  input.classList.toggle("input-error", bad);
  input.closest("[data-row]").querySelector("[data-bad]").classList.toggle("hidden", !bad);
  input.setCustomValidity(bad ? "Not a Lapse timelapse link." : "");
}

function addLapseRow(box, link = "") {
  const row = rowTemplate.content.firstElementChild.cloneNode(true);
  const input = row.querySelector("input");
  input.value = link;
  input.addEventListener("input", () => { if (input.classList.contains("input-error")) checkLapse(input); syncLapse(); });
  input.addEventListener("change", () => checkLapse(input));
  input.addEventListener("invalid", () => { if (box === savedRows) earlier.open = true; });
  input.addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    event.preventDefault();  // Enter starts the next row instead of shipping
    if (input.value.trim()) addLapseRow(newRows).focus();
  });
  row.querySelector("[data-remove]").addEventListener("click", () => {
    if (box === newRows && newRows.children.length === 1) input.value = "";
    else row.remove();
    syncLapse();
  });
  box.append(row);
  return input;
}

const shipped = new Set(JSON.parse(document.getElementById("lapse-saved")?.textContent || "[]"));
for (const link of lapseValue.value.split(/\s+/).filter(Boolean)) {
  checkLapse(addLapseRow(shipped.has(link) ? savedRows : newRows, link));
}
addLapseRow(newRows);
lapseBox.querySelector("[data-lapse-add]").addEventListener("click", () => addLapseRow(newRows).focus());
lapseValue.hidden = true;
lapseBox.querySelector("[data-lapse-ui]").hidden = false;
syncLapse();
