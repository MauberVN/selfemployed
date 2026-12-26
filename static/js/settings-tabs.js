/* The sections of the settings window: the column on the left switches the panel on the right.
   Without this script every section is shown one under another (the CSS only hides panels when
   <html> has the class "js"). Arrow keys move between the tabs, as in any tab list. */
(function () {
  var root = document.querySelector("[data-settings-window]");
  if (!root) return;
  var tabs = Array.prototype.slice.call(root.querySelectorAll('[role="tab"]'));
  var panels = Array.prototype.slice.call(root.querySelectorAll('[role="tabpanel"]'));
  var prefsForm = document.getElementById("prefs-form");
  var sectionField = root.querySelector("[data-section-field]");

  function show(key, focus) {
    tabs.forEach(function (tab) {
      var on = tab.dataset.section === key;
      tab.classList.toggle("is-active", on);
      tab.setAttribute("aria-selected", on ? "true" : "false");
      tab.tabIndex = on ? 0 : -1;
      if (on && focus) tab.focus();
    });
    panels.forEach(function (panel) {
      panel.classList.toggle("is-active", panel.dataset.section === key);
    });
    // the sections of the settings share one form; the backup has its own forms
    if (prefsForm) prefsForm.hidden = key === "backup";
    // the password and the code phrase belong to the section "login"
    root.querySelectorAll("[data-extra]").forEach(function (extra) {
      extra.classList.toggle("is-inactive", extra.dataset.extra !== key);
    });
    if (sectionField) sectionField.value = key;
  }

  tabs.forEach(function (tab, index) {
    tab.addEventListener("click", function () { show(tab.dataset.section, false); });
    tab.addEventListener("keydown", function (event) {
      var next = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[event.key];
      if (next === undefined && event.key !== "Home" && event.key !== "End") return;
      event.preventDefault();
      var target = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1
        : (index + next + tabs.length) % tabs.length;
      show(tabs[target].dataset.section, true);
    });
  });
  show(root.dataset.active || tabs[0].dataset.section, false);

  // a changed setting is saved at once, one after another
  if (!prefsForm) return;
  var queue = Promise.resolve();
  var pending = 0;
  var visible = false;
  prefsForm.addEventListener("submit", function (event) { event.preventDefault(); });
  document.addEventListener("change", function (event) {
    if (event.target.form !== prefsForm) return;  // also the fields outside it (form="prefs-form")
    var body = new FormData(prefsForm);
    // only these change what the page behind looks like
    if (/^(language|theme|currency|decimal)/.test(event.target.name)) visible = true;
    pending += 1;
    queue = queue.then(function () {
      return fetch(prefsForm.action, {
        method: "POST", body: body, credentials: "same-origin",
        headers: { "X-Requested-With": "fetch" },
      }).then(function (response) {
        pending -= 1;
        if (response.status !== 204) { window.location.reload(); return; }
        var parent = window.parent;
        // after the last of several quick changes the page behind shows them all
        if (!pending && visible && parent !== window && typeof parent.settingsChanged === "function") parent.settingsChanged();
      });
    }).catch(function () { window.location.reload(); });
  });
})();

/* The backup file: chosen with the button or dropped on the area; the restore button stays
   unavailable until there is one. */
(function () {
  var form = document.querySelector(".import-form");
  if (!form) return;
  var file = form.querySelector('input[type="file"]');
  var zone = form.querySelector("[data-drop-zone]");
  var name = form.querySelector("[data-drop-name]");
  var button = form.querySelector('button[type="submit"]');
  function sync() {
    var chosen = file.files.length ? file.files[0].name : "";
    button.disabled = !chosen;
    name.textContent = chosen;
    name.title = chosen;
    if (chosen) zone.classList.remove("is-invalid");
  }
  file.addEventListener("change", sync);
  // a file dropped beside the area must not replace the window with its content
  ["dragover", "drop"].forEach(function (type) {
    window.addEventListener(type, function (event) { event.preventDefault(); });
  });
  ["dragenter", "dragover"].forEach(function (type) {
    zone.addEventListener(type, function (event) { event.preventDefault(); zone.classList.add("is-over"); });
  });
  zone.addEventListener("dragleave", function (event) {
    if (!zone.contains(event.relatedTarget)) zone.classList.remove("is-over");
  });
  zone.addEventListener("drop", function (event) {
    event.preventDefault();
    zone.classList.remove("is-over");
    if (!event.dataTransfer.files.length) return;
    var transfer = new DataTransfer();
    transfer.items.add(event.dataTransfer.files[0]);
    file.files = transfer.files;
    sync();
  });
  sync();
})();
