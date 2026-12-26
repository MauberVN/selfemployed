/* After a failed submit move focus to the first invalid field.
   Pages that set autofocus on purpose (login, first launch) keep it:
   the error text there is announced by role="alert". */
(function () {
  if (document.querySelector("[autofocus]")) return;
  var invalid = document.querySelector(".is-invalid");
  if (invalid && !invalid.disabled) invalid.focus();
})();
/* A red field loses its mark as soon as it is changed. */
(function () {
  function calm(event) {
    var field = event.target;
    if (!field.classList || !field.classList.contains("is-invalid")) return;
    field.classList.remove("is-invalid");
    field.removeAttribute("aria-invalid");
  }
  document.addEventListener("input", calm, true);
  document.addEventListener("change", calm, true);
})();
