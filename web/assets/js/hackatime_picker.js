// The Ship form's Hackatime picker: the person's projects with this week's hours, filtered as they type, several
// at once. Only names from that list can be picked (the server checks again). The chosen names go to a hidden field,
// comma separated. Picking one closes the list; clicking or focusing the box opens it again.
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

  const same = (a, b) => a.toLowerCase() === b.toLowerCase();
  const has = (name) => chosen.some((c) => same(c, name));
  const find = (name) => projects.find((p) => same(p.name, name));

  function save() {
    field.value = chosen.join(", ");
    box.querySelectorAll("[data-chip]").forEach((chip) => chip.remove());
    for (const name of chosen) {
      const project = find(name);
      const chip = document.createElement("span");
      chip.dataset.chip = "";
      // A saved name Hackatime doesn't list this week shows red, so it's clear which one to remove.
      chip.className = `badge gap-1 ${project || !projects.length ? "badge-primary" : "badge-error"}`;
      chip.textContent = project ? `${name} · ${project.hours} h` : name;
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "×";
      remove.ariaLabel = `Remove ${name}`;
      remove.addEventListener("click", () => drop(name));
      chip.append(remove);
      box.insertBefore(chip, search);
    }
  }

  function close() {
    list.classList.add("hidden");
  }

  function pick(project) {
    if (!has(project.name)) chosen.push(project.name);
    search.value = "";
    save();
    close();
  }

  function drop(name) {
    chosen = chosen.filter((c) => c !== name);
    save();
    show();
  }

  function option(project) {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "flex w-full justify-between gap-3 px-3 py-2 text-left hover:bg-base-200";
    const hours = document.createElement("span");
    hours.className = "tabular-nums text-base-content/60";
    hours.textContent = `${project.hours} h`;
    button.append(project.name, hours);
    button.addEventListener("mousedown", (event) => { event.preventDefault(); pick(project); });
    item.append(button);
    return item;
  }

  function show() {
    const typed = search.value.trim().toLowerCase();
    const matches = projects.filter((p) => !has(p.name) && p.name.toLowerCase().includes(typed));
    const items = matches.slice(0, 50).map(option);
    if (typed && !matches.length && projects.length) {
      const none = document.createElement("li");
      none.className = "px-3 py-2 text-base-content/60";
      none.textContent = list.dataset.none;
      items.push(none);
    }
    list.replaceChildren(...items);
    list.classList.toggle("hidden", !items.length || document.activeElement !== search);
  }

  box.addEventListener("click", (event) => {
    if (event.target.closest("button")) return;  // a chip's ×
    search.focus();
    show();
  });
  search.addEventListener("focus", show);
  search.addEventListener("input", show);
  search.addEventListener("blur", close);
  search.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();  // never ships the form
      const first = list.classList.contains("hidden") ? null : list.querySelector("button");
      if (first) first.dispatchEvent(new MouseEvent("mousedown"));
      else show();
    } else if (event.key === "Backspace" && !search.value && chosen.length) {
      drop(chosen[chosen.length - 1]);
    } else if (event.key === "Escape") {
      close();
    }
  });

  fetch(picker.dataset.url, { headers: { Accept: "application/json" } })
    .then((r) => (r.ok ? r.json() : { projects: null }))
    .then((answer) => {
      projects = answer.projects || [];
      if (!answer.projects) hint.textContent = hint.dataset.failed;
      else if (!projects.length) hint.textContent = hint.dataset.empty;
      save();
      if (document.activeElement === search) show();
    })
    .catch(() => { hint.textContent = hint.dataset.failed; });
  save();
})();
