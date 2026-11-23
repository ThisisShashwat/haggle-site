// The Ship form's Hackatime picker: the person's projects with this week's hours, filtered as they type, several
// at once. The chosen names go to a hidden field, comma separated. If Hackatime can't list them, typed names work.
(() => {
  const picker = document.querySelector("[data-picker]");
  if (!picker) return;
  const field = picker.querySelector("input[type=hidden]");
  const box = picker.querySelector("[data-box]");
  const search = picker.querySelector("[data-search]");
  const list = picker.querySelector("[data-list]");
  const hint = picker.querySelector("[data-hint]");
  let projects = [];
  let chosen = field.value.split(",").map((n) => n.trim()).filter(Boolean);

  const has = (name) => chosen.some((c) => c.toLowerCase() === name.toLowerCase());
  const hoursOf = (name) => projects.find((p) => p.name.toLowerCase() === name.toLowerCase())?.hours;

  function save() {
    field.value = chosen.join(", ");
    box.querySelectorAll("[data-chip]").forEach((chip) => chip.remove());
    for (const name of chosen) {
      const chip = document.createElement("span");
      chip.dataset.chip = "";
      chip.className = "badge badge-primary gap-1";
      const hours = hoursOf(name);
      chip.textContent = hours === undefined ? name : `${name} · ${hours} h`;
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "×";
      remove.ariaLabel = `Remove ${name}`;
      remove.addEventListener("click", () => drop(name));
      chip.append(remove);
      box.insertBefore(chip, search);
    }
  }

  function add(name) {
    name = name.trim();
    if (name && !name.includes(",") && !has(name)) chosen.push(name);
    search.value = "";
    save();
    show();
    search.focus();
  }

  function drop(name) {
    chosen = chosen.filter((c) => c !== name);
    save();
    show();
  }

  function option(text, onPick) {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "flex w-full justify-between gap-3 px-3 py-2 text-left hover:bg-base-200";
    button.append(...text);
    button.addEventListener("mousedown", (event) => { event.preventDefault(); onPick(); });
    item.append(button);
    return item;
  }

  function show() {
    const typed = search.value.trim();
    const matches = projects.filter((p) => !has(p.name) && p.name.toLowerCase().includes(typed.toLowerCase()));
    const items = matches.slice(0, 50).map((p) => {
      const hours = document.createElement("span");
      hours.className = "tabular-nums text-base-content/60";
      hours.textContent = `${p.hours} h`;
      return option([p.name, hours], () => add(p.name));
    });
    if (typed && !matches.some((p) => p.name.toLowerCase() === typed.toLowerCase()) && !has(typed)) {
      items.push(option([`Use “${typed}”`], () => add(typed)));
    }
    list.replaceChildren(...items);
    list.classList.toggle("hidden", !items.length || document.activeElement !== search);
  }

  search.addEventListener("focus", show);
  search.addEventListener("input", show);
  search.addEventListener("blur", () => list.classList.add("hidden"));
  search.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      const first = list.querySelector("button");
      if (first) first.dispatchEvent(new MouseEvent("mousedown"));
    } else if (event.key === "Backspace" && !search.value && chosen.length) {
      drop(chosen[chosen.length - 1]);
    } else if (event.key === "Escape") {
      list.classList.add("hidden");
    }
  });

  fetch(picker.dataset.url, { headers: { Accept: "application/json" } })
    .then((r) => (r.ok ? r.json() : { projects: null }))
    .then((answer) => {
      projects = answer.projects || [];
      if (!answer.projects) hint.textContent = "We couldn't list your Hackatime projects. Type each project's name and press Enter.";
      save();
      if (document.activeElement === search) show();
    })
    .catch(() => {});
  save();
})();
