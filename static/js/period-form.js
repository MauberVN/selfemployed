/* Statistics: a chosen or typed date of the period is applied at once. */
(function () {
  var form = document.querySelector(".period-form");
  if (!form) return;
  form.addEventListener("change", function () {
    if (form.elements.from.value && form.elements.to.value) form.submit();
  });
})();
