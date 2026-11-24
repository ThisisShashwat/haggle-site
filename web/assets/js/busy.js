// Any button that starts something slow (sending a form, going to another page or a sign-in) shows a spinner at once
// and can't be pressed twice. `data-busy="Checking your repo"` swaps its words too. Forms and links whose own script
// handles the click (it calls preventDefault) are left alone, and so are new tabs and downloads.
const SPINNER = '<span class="loading loading-spinner loading-sm"></span>';

function busy(button) {
  if (!button || button.dataset.was !== undefined) return;
  button.dataset.was = button.innerHTML;
  button.innerHTML = `${SPINNER} ${button.dataset.busy || button.textContent.trim()}`;
  button.classList.add("pointer-events-none");
  button.setAttribute("aria-busy", "true");
}

function leavesThePage(link, event) {
  if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return false;
  if (link.target === "_blank" || link.hasAttribute("download") || !/^https?:$/.test(link.protocol)) return false;
  return !(link.origin === location.origin && link.pathname === location.pathname && link.search === location.search);
}

document.addEventListener("submit", (event) => {
  const form = event.target;
  if (event.defaultPrevented || form.target === "_blank") return;
  if (form.dataset.sent) return event.preventDefault();  // a second press while the first is on its way
  form.dataset.sent = "1";
  busy(event.submitter || form.querySelector("button:not([type=button])"));
});

document.addEventListener("click", (event) => {
  const link = event.target.closest("a.btn[href]");
  if (link && leavesThePage(link, event)) busy(link);
});

window.addEventListener("pageshow", (event) => {  // back to a page from the browser's cache: as it was
  if (!event.persisted) return;
  document.querySelectorAll("[data-was]").forEach((button) => {
    button.innerHTML = button.dataset.was;
    delete button.dataset.was;
    button.classList.remove("pointer-events-none");
    button.removeAttribute("aria-busy");
  });
  document.querySelectorAll("form[data-sent]").forEach((form) => delete form.dataset.sent);
});
