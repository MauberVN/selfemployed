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

  // another service means its price: what was typed for the previous one is dropped
  function fillPrice(select) {
    var row = select.closest("[data-item-row]");
    var option = select.options[select.selectedIndex];
    var price = row.querySelector('input[name$="-unit_price"]');
    var quantity = row.querySelector('input[name$="-quantity"]');
    if (!price || !option) return;
    price.value = option.dataset.price ? option.dataset.price.replace(".", ",") : "";
    price.classList.remove("is-invalid");
    if (quantity && quantity.value === "") quantity.value = "1";
  }

  rows.addEventListener("change", function (event) {
    if (event.target.matches('select[name$="-service"]')) fillPrice(event.target);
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
/* Order form: the dates that would be filled in automatically are shown at once; "substitute
   this client"; the section of the dates stays as it was left. */
(function () {
  var rows = document.getElementById("item-rows");
  var form = rows && rows.closest("form");
  if (!form) return;

  var use = form.querySelector("[data-use-client]");
  if (use) use.addEventListener("click", function (event) {
    event.preventDefault();
    var client = document.getElementById("id_client");
    client.value = use.value;
    client.dispatchEvent(new Event("change", { bubbles: true }));
    ["id_new_phone", "id_new_name"].forEach(function (id) {
      var field = document.getElementById(id);
      if (field) { field.value = ""; field.classList.remove("is-invalid"); }
    });
    client.focus();
  });

  var details = form.querySelector("[data-dates]");
  var opened = form.querySelector("[data-dates-open]");
  if (details && opened) details.addEventListener("toggle", function () { opened.value = details.open ? "1" : ""; });

  var accepted = document.getElementById("id_accepted_at");
  var planned = document.getElementById("id_planned_at");
  var dialog = document.getElementById("datetime-dialog");
  if (!accepted || !planned || !dialog) return;
  var editing = accepted.defaultValue !== "";
  // a date is "automatic" while nobody chose it: it is shown, but sent empty, so that the
  // server (and the database) calculates it exactly as before
  var auto = new Set();
  [accepted, planned].forEach(function (input) { if (!input.value) auto.add(input); });

  // wall-clock times of the application time zone, kept as UTC so that nothing is converted
  function now() {
    var parts = {};
    new Intl.DateTimeFormat("en-GB", {
      timeZone: dialog.dataset.tz || undefined, year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", hourCycle: "h23"
    }).formatToParts(new Date()).forEach(function (part) { parts[part.type] = Number(part.value); });
    return Date.UTC(parts.year, parts.month - 1, parts.day, parts.hour, parts.minute);
  }
  function parse(text) {
    var found = /^(\d{2})\.(\d{2})\.(\d{4}) (\d{2}):(\d{2})$/.exec(text);
    return found ? Date.UTC(+found[3], found[2] - 1, +found[1], +found[4], +found[5]) : null;
  }
  function format(time) {
    var iso = new Date(time).toISOString();
    return iso.slice(8, 10) + "." + iso.slice(5, 7) + "." + iso.slice(0, 4) + " " + iso.slice(11, 16);
  }
  // sum of "duration of the service x quantity" over the lines on the page, in seconds
  function duration() {
    var total = 0;
    rows.querySelectorAll("[data-item-row]").forEach(function (row) {
      if (row.hidden) return;
      var select = row.querySelector("select");
      var option = select && select.options[select.selectedIndex];
      var quantity = parseInt(row.querySelector('input[name$="-quantity"]').value, 10) || 0;
      if (option && option.dataset.duration) total += Number(option.dataset.duration) * quantity;
    });
    return total;
  }
  function show() {
    if (auto.has(accepted)) accepted.value = format(now());
    var from = parse(accepted.value);
    if (auto.has(planned) && from !== null) planned.value = format(from + duration() * 1000);
  }

  // a changed line recalculates the planned date (as the database does)
  function linesChanged() {
    if (editing) auto.add(planned);
    show();
  }
  rows.addEventListener("input", linesChanged);
  rows.addEventListener("change", linesChanged);
  rows.addEventListener("click", function (event) {
    if (event.target.closest("[data-remove-row]")) linesChanged();
  });
  [accepted, planned].forEach(function (input) {
    input.addEventListener("change", function () {
      if (input.value) auto.delete(input); else auto.add(input);
      // a new date of acceptance moves an untouched planned date with it
      if (input === accepted && editing && planned.value === planned.defaultValue) auto.add(planned);
      show();
    });
  });
  form.addEventListener("submit", function () {
    auto.forEach(function (input) { input.value = ""; });
    setTimeout(show, 0);
  });
  show();
})();
