// Dark mode toggle. The choice stays in this browser and is applied before the page paints.
const root = document.documentElement;

document.addEventListener("DOMContentLoaded", () => {
  const toggle = document.getElementById("theme-toggle");
  toggle.checked = root.dataset.theme === "haggle-dark";
  toggle.addEventListener("change", () => {
    root.dataset.theme = toggle.checked ? "haggle-dark" : "haggle";
    localStorage.theme = root.dataset.theme;
  });
});

root.dataset.theme = localStorage.theme || "haggle";
