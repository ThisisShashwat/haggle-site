// The Ship form after a week's first ship: each saved field shows read-only, and Edit turns just that one back into its input.
document.querySelectorAll("[data-edit]").forEach((button) => button.addEventListener("click", () => {
  const field = button.closest("[data-field]");
  field.querySelector("[data-frozen]").remove();
  const input = field.querySelector("[hidden]");
  input.hidden = false;
  input.querySelector("input:not([type=hidden]), textarea")?.focus();
}));
