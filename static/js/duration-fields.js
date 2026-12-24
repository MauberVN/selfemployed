/* Days, hours and minutes of a service: only digits, and a number outside the limits
   (the min / max of the field) is replaced with the nearest allowed one. */
(function () {
  document.querySelectorAll(".duration-row input[type=number]").forEach(function (input) {
    input.addEventListener("keydown", function (event) {
      if (["e", "E", "+", "-", ".", ","].indexOf(event.key) !== -1) event.preventDefault();
    });
    input.addEventListener("change", function () {
      var value = Math.trunc(Math.abs(Number(input.value) || 0));
      if (input.max !== "") value = Math.min(value, Number(input.max));
      input.value = String(Math.max(value, Number(input.min) || 0));
    });
  });
})();
