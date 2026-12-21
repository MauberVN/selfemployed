/* The phone number follows the template of the chosen country code (data-template of the option):
   the placeholder shows it and typed digits are arranged by it. A number typed with "+" or with
   a national prefix is left as typed; the server reads it. */
(function () {
  document.querySelectorAll("select[data-phone-code]").forEach(function (select) {
    var input = select.form.querySelector("input[data-phone]");
    if (!input) return;
    var template = function () { return select.options[select.selectedIndex].dataset.template; };
    function format() {
      var value = input.value;
      var digits = value.replace(/\D/g, "");
      var pattern = template();
      var length = pattern.split("X").length - 1;
      if (!digits || value.trim().charAt(0) === "+" || digits.length > length) return;
      // Belarusian, Ukrainian and Lithuanian numbers do not start with the national prefix
      if (select.value !== "7" && select.value !== "48" && select.value !== "371" &&
          (digits.charAt(0) === "0" || digits.indexOf("80") === 0)) return;
      var out = "";
      var used = 0;
      for (var i = 0; i < pattern.length && used < digits.length; i += 1) {
        out += pattern.charAt(i) === "X" ? digits.charAt(used++) : pattern.charAt(i);
      }
      input.value = out;
    }
    input.addEventListener("input", function (event) {
      // while erasing, the separators are not put back
      if (!event.inputType || event.inputType.indexOf("delete") !== 0) format();
    });
    select.addEventListener("change", function () { input.placeholder = template(); format(); });
  });
})();
