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
    // the sections of the settings form share one form and one save button; the backup has its own forms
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
})();
