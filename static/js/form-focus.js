/* After a failed submit move focus to the first invalid field.
   Pages that set autofocus on purpose (login, first launch) keep it:
   the error text there is announced by role="alert". */
(function () {
  if (document.querySelector("[autofocus]")) return;
  var invalid = document.querySelector(".is-invalid");
  if (invalid && !invalid.disabled) invalid.focus();
})();
