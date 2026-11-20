// Dark mode, applied before the page paints. A choice made with the toggle stays in this browser.
// Without one: light by day (7:00 to 19:00 local time), the system's light or dark setting at night.
const root = document.documentElement;

function savedTheme() {
  try { return localStorage.theme; } catch { return null; }  // private windows can block storage
}

function firstVisitTheme() {
  const hour = new Date().getHours();
  const night = hour < 7 || hour >= 19;
  return night && matchMedia("(prefers-color-scheme: dark)").matches ? "haggle-dark" : "haggle";
}

document.addEventListener("DOMContentLoaded", () => {
  const toggle = document.getElementById("theme-toggle");
  toggle.checked = root.dataset.theme === "haggle-dark";
  toggle.addEventListener("change", () => {
    root.dataset.theme = toggle.checked ? "haggle-dark" : "haggle";
    try { localStorage.theme = root.dataset.theme; } catch {}
  });
});

root.dataset.theme = savedTheme() || firstVisitTheme();
