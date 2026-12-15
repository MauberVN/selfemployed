/* Deletion dialog: the submit button names what will happen in the chosen mode
   (data-submit-label on each radio). Without JavaScript the button keeps its default label. */
(function () {
  var button = document.getElementById("delete-submit");
  if (!button) return;
  function update() {
    var checked = document.querySelector('input[name="mode"]:checked');
    if (checked && checked.dataset.submitLabel) button.textContent = checked.dataset.submitLabel;
  }
  document.addEventListener("change", function (event) {
    if (event.target && event.target.name === "mode") update();
  });
  update();
})();
