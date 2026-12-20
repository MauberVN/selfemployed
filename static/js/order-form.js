/* Order form: add and remove lines, copy the service price into the price field, hide the
   "new client" fields when a client is chosen, keep the save button honest.

   A saved line is removed by setting its hidden DELETE flag and hiding it (the server deletes
   it when the form is saved); a line that was added on this page is simply dropped.
   When no line is left the order cannot be saved: the button is disabled and a hint is shown
   (the server checks the same rule). Without JavaScript the form still works for a new order:
   it has one empty line and the new client fields are always visible. */
(function () {
  var rows = document.getElementById("item-rows");
  if (!rows) return;
  var prefix = rows.dataset.prefix;
  var total = document.getElementById("id_" + prefix + "-TOTAL_FORMS");
  var template = document.getElementById("item-template");
  var addButton = document.getElementById("add-item");
  var emptyHint = document.getElementById("items-empty");
  var saveButton = document.getElementById("save-order");

  function visibleRows() {
    return Array.prototype.filter.call(rows.querySelectorAll("[data-item-row]"), function (row) {
      return !row.hidden;
    });
  }

  function sync() {
    var none = visibleRows().length === 0;
    if (emptyHint) emptyHint.hidden = !none;
    if (saveButton) saveButton.disabled = none;
  }

  function revealRemoveButtons(scope) {
    scope.querySelectorAll("[data-remove-row]").forEach(function (button) { button.hidden = false; });
  }

  function deleteFlag(row) {
    return row.querySelector('input[name$="-DELETE"]');
  }

  // a price that was typed by hand is never overwritten by a service change
  function fillPrice(select) {
    var row = select.closest("[data-item-row]");
    var option = select.options[select.selectedIndex];
    var price = row.querySelector('input[name$="-unit_price"]');
    var quantity = row.querySelector('input[name$="-quantity"]');
    if (!price || !option || !option.dataset.price) return;
    if (price.value === "" || price.dataset.manual !== "1") {
      price.value = option.dataset.price.replace(".", ",");
      price.dataset.manual = "0";
    }
    if (quantity && quantity.value === "") quantity.value = "1";
  }

  rows.addEventListener("change", function (event) {
    if (event.target.matches('select[name$="-service"]')) fillPrice(event.target);
  });
  rows.addEventListener("input", function (event) {
    if (event.target.matches('input[name$="-unit_price"]')) event.target.dataset.manual = "1";
  });

  rows.addEventListener("click", function (event) {
    var button = event.target.closest("[data-remove-row]");
    if (!button) return;
    var row = button.closest("[data-item-row]");
    var flag = deleteFlag(row);
    var visible = visibleRows();
    var neighbour = visible[visible.indexOf(row) + 1] || visible[visible.indexOf(row) - 1];
    if (flag) {
      // a saved line: mark it for deletion on the server and hide it
      flag.value = "1";
      row.hidden = true;
    } else {
      // the form indexes may have gaps: Django treats a missing line as empty
      row.remove();
    }
    sync();
    if (neighbour) {
      var field = neighbour.querySelector("select, input:not([type=hidden])");
      if (field) field.focus();
    } else if (addButton) {
      addButton.focus();
    }
  });

  // after a failed save the lines that were removed stay removed
  rows.querySelectorAll("[data-item-row]").forEach(function (row) {
    var flag = deleteFlag(row);
    if (flag && flag.value && flag.value !== "False" && flag.value !== "0") row.hidden = true;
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
      sync();
      var select = row.querySelector("select");
      if (select) select.focus();
    });
  }
  sync();

  // new client fields: shown only while "new client" is selected
  var client = document.getElementById("id_client");
  var fresh = document.getElementById("new-client");
  if (client && fresh) {
    var syncClient = function () { fresh.hidden = client.value !== ""; };
    client.addEventListener("change", syncClient);
    syncClient();
  }
})();
