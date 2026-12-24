/* Numeric and date fields take only the characters they can hold: typing or pasting anything
   else does nothing. The server still checks every value. */
(function () {
  function rule(input) {
    if (input.matches("[data-date], [data-datetime]")) return /^[0-9.\/: -]*$/;
    if (input.inputMode === "decimal") return /^\d*([.,]\d{0,2})?$/;
    if (input.inputMode === "numeric" || input.type === "number") return /^\d*$/;
    return null;
  }
  document.addEventListener("beforeinput", function (event) {
    var input = event.target;
    if (!(input instanceof HTMLInputElement) || event.inputType.indexOf("insert") !== 0) return;
    var allowed = rule(input);
    if (!allowed) return;
    var added = event.data !== null ? event.data
      : event.dataTransfer ? event.dataTransfer.getData("text") : "";
    // a number field does not tell where the caret is: only the added characters are checked
    var next = input.type === "number" ? added
      : input.value.slice(0, input.selectionStart) + added + input.value.slice(input.selectionEnd);
    if (!allowed.test(next)) event.preventDefault();
  });
})();
