/* A styled window for date fields: input[data-datetime] (date and time) and input[data-date]
   (the date only, "dd.mm.yyyy").

   The native date-time pickers of browsers cannot be styled and look different everywhere, so
   a date can be typed, or chosen in one <dialog> that the calendar button opens: a month,
   the time and Save / Cancel. A wrongly typed value is corrected when the field is left
   (31.02 becomes the last day of February, a missing year is the current one). The field
   shows and sends "dd.mm.yyyy hh:mm", which the server reads.

   Progressive enhancement: without JavaScript (or without <dialog>) the field is an ordinary text
   input in which the same format can be typed. "Today" is taken in the time zone of the application
   (data-tz), not of the browser, so it agrees with the dates the server shows. */
(function () {
  var dialog = document.getElementById("datetime-dialog");
  var fields = document.querySelectorAll("input[data-datetime], input[data-date]");
  if (!dialog || !fields.length || typeof dialog.showModal !== "function") return;

  var lang = document.documentElement.lang || "ru";
  var tz = dialog.dataset.tz || undefined;
  var grid = dialog.querySelector("[data-picker-grid]");
  var monthLabel = dialog.querySelector("[data-picker-month]");
  var hourInput = dialog.querySelector("[data-picker-hour]");
  var minuteInput = dialog.querySelector("[data-picker-minute]");
  var spriteBase = (function () {
    var use = document.querySelector("svg.bi use");
    return use ? use.getAttribute("href").split("#")[0] : "";
  })();

  var target = null;           // the input being edited
  var view = { y: 0, m: 0 };   // the month on show (m: 0-11)
  var chosen = { y: 0, m: 0, d: 1 };
  var focusDay = null;         // the day that has keyboard focus

  function pad(n) { return (n < 10 ? "0" : "") + n; }

  function now() {
    var parts = new Intl.DateTimeFormat("en-GB", {
      timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", hourCycle: "h23"
    }).formatToParts(new Date());
    var get = function (type) {
      return parseInt(parts.filter(function (p) { return p.type === type; })[0].value, 10);
    };
    return { y: get("year"), m: get("month") - 1, d: get("day"), h: get("hour"), min: get("minute") };
  }

  function parse(text) {
    var found = /^\s*(\d{1,2})\.(\d{1,2})\.(\d{4})(?:\s+(\d{1,2}):(\d{2}))?\s*$/.exec(text || "");
    if (!found) return null;
    return { y: +found[3], m: +found[2] - 1, d: +found[1], h: +(found[4] || 0), min: +(found[5] || 0) };
  }

  function format(v) {
    return pad(v.d) + "." + pad(v.m + 1) + "." + v.y + " " + pad(v.h) + ":" + pad(v.min);
  }

  function capitalize(text) { return text.charAt(0).toUpperCase() + text.slice(1); }

  // ---- the calendar
  function render() {
    var first = new Date(view.y, view.m, 1);
    monthLabel.textContent = capitalize(
      new Intl.DateTimeFormat(lang, { month: "long", year: "numeric" }).format(first)
    );
    grid.textContent = "";
    var weekday = new Intl.DateTimeFormat(lang, { weekday: "short" });
    for (var i = 0; i < 7; i++) {  // 2024-01-01 is a Monday: the week starts on Monday
      var head = document.createElement("span");
      head.className = "picker-weekday";
      head.setAttribute("aria-hidden", "true");
      head.textContent = weekday.format(new Date(2024, 0, 1 + i));
      grid.appendChild(head);
    }
    var offset = (first.getDay() + 6) % 7;
    var today = now();
    var longDate = new Intl.DateTimeFormat(lang, { day: "numeric", month: "long", year: "numeric" });
    for (var cell = 0; cell < 42; cell++) {
      var date = new Date(view.y, view.m, 1 - offset + cell);
      var button = document.createElement("button");
      button.type = "button";
      button.className = "picker-day";
      button.textContent = String(date.getDate());
      button.setAttribute("aria-label", longDate.format(date));
      button.dataset.y = date.getFullYear();
      button.dataset.m = date.getMonth();
      button.dataset.d = date.getDate();
      var same = function (a, b) { return a.y === b.y && a.m === b.m && a.d === b.d; };
      var value = { y: date.getFullYear(), m: date.getMonth(), d: date.getDate() };
      if (date.getMonth() !== view.m) button.classList.add("is-outside");
      if (same(value, today)) button.classList.add("is-today");
      if (same(value, chosen)) {
        button.classList.add("is-selected");
        button.setAttribute("aria-pressed", "true");
      } else {
        button.setAttribute("aria-pressed", "false");
      }
      button.tabIndex = same(value, focusDay || chosen) ? 0 : -1;
      grid.appendChild(button);
    }
    // the day that should take the Tab stop must exist in this month; otherwise the first day does
    if (!grid.querySelector('.picker-day[tabindex="0"]')) {
      var firstInMonth = grid.querySelector(".picker-day:not(.is-outside)");
      if (firstInMonth) firstInMonth.tabIndex = 0;
    }
  }

  function showMonth(y, m) {
    var date = new Date(y, m, 1);
    view.y = date.getFullYear();
    view.m = date.getMonth();
    render();
  }

  function moveFocus(days) {
    var base = focusDay || chosen;
    var date = new Date(base.y, base.m, base.d + days);
    focusDay = { y: date.getFullYear(), m: date.getMonth(), d: date.getDate() };
    if (focusDay.y !== view.y || focusDay.m !== view.m) {
      view.y = focusDay.y;
      view.m = focusDay.m;
    }
    render();
    var button = grid.querySelector('.picker-day[tabindex="0"]');
    if (button) button.focus();
  }

  function moveMonths(months) {
    var base = focusDay || chosen;
    var date = new Date(base.y, base.m + months, 1);
    var last = new Date(date.getFullYear(), date.getMonth() + 1, 0).getDate();
    focusDay = { y: date.getFullYear(), m: date.getMonth(), d: Math.min(base.d, last) };
    view.y = focusDay.y;
    view.m = focusDay.m;
    render();
    var button = grid.querySelector('.picker-day[tabindex="0"]');
    if (button) button.focus();
  }

  grid.addEventListener("click", function (event) {
    var button = event.target.closest(".picker-day");
    if (!button) return;
    chosen = { y: +button.dataset.y, m: +button.dataset.m, d: +button.dataset.d };
    focusDay = chosen;
    view.y = chosen.y;
    view.m = chosen.m;
    render();
    var again = grid.querySelector(".picker-day.is-selected");
    if (again) again.focus();
  });

  grid.addEventListener("keydown", function (event) {
    var keys = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };
    if (event.key in keys) {
      event.preventDefault();
      moveFocus(keys[event.key]);
    } else if (event.key === "PageUp" || event.key === "PageDown") {
      event.preventDefault();
      moveMonths(event.key === "PageUp" ? -1 : 1);
    } else if (event.key === "Home" || event.key === "End") {
      event.preventDefault();
      var base = focusDay || chosen;
      var weekdayIndex = (new Date(base.y, base.m, base.d).getDay() + 6) % 7;
      moveFocus(event.key === "Home" ? -weekdayIndex : 6 - weekdayIndex);
    }
  });

  dialog.querySelector("[data-picker-prev]").addEventListener("click", function () { showMonth(view.y, view.m - 1); });
  dialog.querySelector("[data-picker-next]").addEventListener("click", function () { showMonth(view.y, view.m + 1); });
  dialog.querySelector("[data-picker-prev]").setAttribute("aria-label", dialog.dataset.prev);
  dialog.querySelector("[data-picker-next]").setAttribute("aria-label", dialog.dataset.next);

  // ---- what is typed
  function clamp(value, low, high) { return Math.min(high, Math.max(low, value)); }

  // Any typed text -> the closest valid date; "" when it holds no digit at all.
  function correct(text, dateOnly) {
    var parts = String(text).split(/\D+/).filter(Boolean);
    if (!parts.length) return "";
    if (parts[0].length >= 6) {  // typed without separators: ddmmyyyy[hhmm]
      var all = parts.join("");
      parts = [all.slice(0, 2), all.slice(2, 4), all.slice(4, 8), all.slice(8, 10), all.slice(10, 12)].filter(Boolean);
    }
    var current = now();
    var number = function (i, fallback) { return parts[i] === undefined ? fallback : parseInt(parts[i], 10); };
    var y = number(2, current.y);
    if (y < 100) y += 2000;
    y = clamp(y, 2000, 2100);
    var m = clamp(number(1, current.m + 1), 1, 12);
    var d = clamp(number(0, current.d), 1, new Date(y, m, 0).getDate());
    var h = clamp(number(3, current.h), 0, 23);
    var min = clamp(number(4, parts[3] === undefined ? current.min : 0), 0, 59);
    var text2 = format({ y: y, m: m - 1, d: d, h: h, min: min });
    return dateOnly ? text2.slice(0, 10) : text2;
  }

  [[hourInput, 23], [minuteInput, 59]].forEach(function (pair) {
    var input = pair[0];
    input.addEventListener("input", function () { input.value = input.value.replace(/\D/g, ""); });
    input.addEventListener("change", function () { input.value = pad(clamp(+input.value || 0, 0, pair[1])); });
    input.addEventListener("focus", function () { input.select(); });
    input.addEventListener("keydown", function (event) {
      if (event.key === "Enter") event.preventDefault();
    });
  });

  // ---- open and save
  function open(input) {
    target = input;
    dialog.querySelector(".picker-time").hidden = input.hasAttribute("data-date");
    var label = document.querySelector('label[for="' + input.id + '"]');
    dialog.setAttribute("aria-label", label ? label.textContent.trim() : dialog.dataset.label);
    var value = parse(correct(input.value)) || now();
    chosen = { y: value.y, m: value.m, d: value.d };
    focusDay = chosen;
    view.y = value.y;
    view.m = value.m;
    hourInput.value = pad(value.h);
    minuteInput.value = pad(value.min);
    render();
    dialog.showModal();
    var selected = grid.querySelector(".picker-day.is-selected") || grid.querySelector('.picker-day[tabindex="0"]');
    if (selected) selected.focus();
  }

  function commit(text) {
    target.value = text;
    target.dispatchEvent(new Event("input", { bubbles: true }));
    target.dispatchEvent(new Event("change", { bubbles: true }));
    dialog.close();
  }

  dialog.querySelector("[data-picker-apply]").addEventListener("click", function () {
    var text = format({ y: chosen.y, m: chosen.m, d: chosen.d, h: clamp(+hourInput.value || 0, 0, 23), min: clamp(+minuteInput.value || 0, 0, 59) });
    commit(target.hasAttribute("data-date") ? text.slice(0, 10) : text);
  });
  dialog.querySelectorAll("[data-picker-cancel]").forEach(function (button) {
    button.addEventListener("click", function () { dialog.close(); });
  });
  // a click on the dark backdrop (outside the window itself) closes it
  dialog.addEventListener("click", function (event) { if (event.target === dialog) dialog.close(); });

  // ---- the fields: a text input that can be typed into, with a calendar button
  fields.forEach(function (input) {
    var dateOnly = input.hasAttribute("data-date");
    input.setAttribute("inputmode", "numeric");
    var wrap = document.createElement("div");
    wrap.className = dateOnly ? "datetime-field is-date-only" : "datetime-field";
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);
    var button = document.createElement("button");
    button.type = "button";
    button.className = "date-button";
    button.setAttribute("aria-label", dialog.dataset.open);
    button.setAttribute("aria-haspopup", "dialog");
    button.innerHTML = '<svg class="bi" aria-hidden="true" focusable="false"><use href="' + spriteBase + '#calendar-event"></use></svg>';
    wrap.appendChild(button);
    button.addEventListener("click", function () { open(input); });
    input.addEventListener("input", function () {
      var clean = input.value.replace(/[^\d.,:\/\- ]/g, "");
      if (clean !== input.value) input.value = clean;
    });
    // "change" also comes before the form is sent with Enter
    input.addEventListener("change", function () { input.value = correct(input.value, dateOnly); });
  });
})();
