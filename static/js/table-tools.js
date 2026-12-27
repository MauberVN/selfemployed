/* Tables. The paged lists are sorted and filtered by the server (links and forms in the column
   headings); the short tables that are shown whole (data-sortable) are sorted and filtered here.
   Also closes an open column filter on a click outside it and on Escape. */
(function () {
  var ARROWS = { ascending: "\u2191", descending: "\u2193", none: "\u2195" };

  function closeFilters(except) {
    document.querySelectorAll("details.col-filter[open]").forEach(function (item) {
      if (item !== except) item.open = false;
    });
  }
  document.addEventListener("click", function (event) { closeFilters(event.target.closest("details.col-filter")); });
  document.addEventListener("keydown", function (event) { if (event.key === "Escape") closeFilters(); });

  function value(row, index) {
    var cell = row.cells[index];
    return cell.dataset.value !== undefined ? cell.dataset.value : cell.textContent.trim();
  }

  document.querySelectorAll("table[data-sortable]").forEach(function (table) {
    var body = table.tBodies[0];

    table.querySelectorAll("th[data-sort]").forEach(function (head) {
      var button = document.createElement("button");
      button.type = "button";
      button.className = "sort-link";
      button.textContent = head.textContent.trim();
      var arrow = document.createElement("span");
      arrow.className = "sort-arrow";
      arrow.setAttribute("aria-hidden", "true");
      // data-sort="asc" / "desc": the rows already come sorted by this column
      var preset = { asc: "ascending", desc: "descending" }[head.dataset.sort] || "none";
      arrow.textContent = ARROWS[preset];
      button.appendChild(arrow);
      head.textContent = "";
      head.appendChild(button);
      head.setAttribute("aria-sort", preset);
      button.addEventListener("click", function () {
        var order = head.getAttribute("aria-sort") === "descending" ? "ascending" : "descending";
        table.querySelectorAll("th[data-sort]").forEach(function (other) {
          other.setAttribute("aria-sort", "none");
          other.querySelector(".sort-arrow").textContent = ARROWS.none;
        });
        head.setAttribute("aria-sort", order);
        arrow.textContent = ARROWS[order];
        var sign = order === "ascending" ? 1 : -1;
        Array.prototype.slice.call(body.rows).sort(function (a, b) {
          var x = value(a, head.cellIndex), y = value(b, head.cellIndex);
          return sign * x.localeCompare(y, document.documentElement.lang, { numeric: true });
        }).forEach(function (row) { body.appendChild(row); });
      });
    });

    var head = table.querySelector("th[data-filter]");
    if (!head) return;
    var names = new Map();
    Array.prototype.forEach.call(body.rows, function (row) {
      names.set(row.dataset.status, row.cells[head.cellIndex].textContent.trim());
    });
    var details = document.createElement("details");
    details.className = "col-filter";
    var summary = document.createElement("summary");
    summary.className = "sort-link";
    summary.textContent = head.textContent.trim();
    var mark = document.createElement("span");
    mark.className = "sort-arrow";
    mark.textContent = "\u25BE";
    summary.appendChild(mark);
    var panel = document.createElement("div");
    panel.className = "col-filter-panel";
    names.forEach(function (text, status) {
      var label = document.createElement("label");
      label.className = "form-check";
      var box = document.createElement("input");
      box.type = "checkbox";
      box.className = "form-check-input";
      box.value = status;
      box.checked = true;  // nothing is filtered out at first
      label.appendChild(box);
      label.appendChild(document.createTextNode(" " + text));
      panel.appendChild(label);
    });
    panel.addEventListener("change", function () {
      var on = Array.prototype.map.call(panel.querySelectorAll("input:checked"), function (box) { return box.value; });
      Array.prototype.forEach.call(body.rows, function (row) {
        row.hidden = on.length > 0 && on.indexOf(row.dataset.status) === -1;
      });
      summary.classList.toggle("is-filtered", on.length > 0 && on.length < names.size);
    });
    details.appendChild(summary);
    details.appendChild(panel);
    head.textContent = "";
    head.appendChild(details);
  });
})();

/* The filter of a column acts as soon as a box is ticked: the page is brought up to date in place
   and the filter stays open. A filter at the edge of the page is moved inside it. */
(function () {
  "use strict";
  if (window.seFilters) return;
  window.seFilters = true;

  // at least one box stays ticked
  document.addEventListener("change", function (event) {
    var panel = event.target.closest(".col-filter-panel");
    if (panel && !panel.querySelector("input:checked")) {
      event.target.checked = true;
      event.stopImmediatePropagation();
    }
  }, true);

  document.addEventListener("change", function (event) {
    var form = event.target.closest("form.col-filter-panel");
    if (!form) return;
    if (!window.seRefresh) { form.submit(); return; }
    var all = Array.prototype.slice.call(document.querySelectorAll("details.col-filter"));
    var column = all.indexOf(form.closest("details"));
    var value = event.target.value;
    window.history.replaceState(null, "", "?" + new URLSearchParams(new FormData(form)).toString());
    window.seRefresh().then(function () {
      var details = document.querySelectorAll("details.col-filter")[column];
      if (!details) return;
      details.open = true;
      var box = details.querySelector('input[value="' + value + '"]');
      if (box) box.focus();
    });
  });

  document.addEventListener("toggle", function (event) {
    var details = event.target;
    if (!details.matches || !details.matches("details.col-filter") || !details.open) return;
    var panel = details.querySelector(".col-filter-panel");
    panel.style.marginLeft = "";
    var over = panel.getBoundingClientRect().right - (document.documentElement.clientWidth - 8);
    if (over > 0) panel.style.marginLeft = -over + "px";
  }, true);
})();
