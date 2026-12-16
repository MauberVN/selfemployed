/* Order form: add and remove lines, copy the service price into the price field,
   hide the "new client" fields when a client is chosen. Without JavaScript the form still
   works: it has one empty line and the new client fields are always visible. */
(function () {
  var rows = document.getElementById("item-rows");
  if (!rows) return;
  var prefix = rows.dataset.prefix;
  var total = document.getElementById("id_" + prefix + "-TOTAL_FORMS");
  var template = document.getElementById("item-template");
  var addButton = document.getElementById("add-item");

  function revealRemoveButtons(scope) {
    scope.querySelectorAll("[data-remove-row]").forEach(function (button) { button.hidden = false; });
  }

  function fillPrice(select) {
    var row = select.closest("[data-item-row]");
    var option = select.options[select.selectedIndex];
    var price = row.querySelector('input[name$="-unit_price"]');
    var quantity = row.querySelector('input[name$="-quantity"]');
    if (!price || !option || !option.dataset.price) return;
    if (price.value === "" || price.dataset.auto === "1") {
      price.value = option.dataset.price.replace(".", ",");
      price.dataset.auto = "1";
    }
    if (quantity && quantity.value === "") quantity.value = "1";
  }

  rows.addEventListener("change", function (event) {
    if (event.target.matches('select[name$="-service"]')) fillPrice(event.target);
  });
  rows.addEventListener("input", function (event) {
    if (event.target.matches('input[name$="-unit_price"]')) event.target.dataset.auto = "0";
  });
  rows.addEventListener("click", function (event) {
    var button = event.target.closest("[data-remove-row]");
    if (!button) return;
    var row = button.closest("[data-item-row]");
    var neighbour = row.nextElementSibling || row.previousElementSibling;
    row.remove();
    // the form indexes may have gaps: Django treats a missing line as empty
    if (neighbour) {
      var field = neighbour.querySelector("select, input:not([type=hidden])");
      if (field) field.focus();
    } else if (addButton) {
      addButton.focus();
    }
  });

  revealRemoveButtons(rows);
  if (addButton && template) {
    addButton.hidden = false;
    addButton.addEventListener("click", function () {
      var index = parseInt(total.value, 10);
      var holder = document.createElement("div");
      holder.innerHTML = template.innerHTML.replace(/__prefix__/g, String(index));
      var row = holder.firstElementChild;
      rows.appendChild(row);
      total.value = String(index + 1);
      revealRemoveButtons(row);
      var select = row.querySelector("select");
      if (select) select.focus();
    });
  }

  // new client fields: shown only while "new client" is selected
  var client = document.getElementById("id_client");
  var fresh = document.getElementById("new-client");
  if (client && fresh) {
    var sync = function () { fresh.hidden = client.value !== ""; };
    client.addEventListener("change", sync);
    sync();
  }
})();
