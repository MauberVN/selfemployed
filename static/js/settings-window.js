/* The Settings button of the navigation opens the settings in a window over the current page.
   The window is a <dialog> with an <iframe>: the settings pages (and their forms, redirects and
   file download) work in it exactly as they do on a page of their own. The frame is loaded when
   the window opens, so it always shows the current state. Without this script (or without
   <dialog>) the button is an ordinary link to the settings page. */
(function () {
  var dialog = document.getElementById("settings-dialog");
  if (!dialog || typeof dialog.showModal !== "function") return;
  var frame = dialog.querySelector("iframe");

  // the page inside the frame reports a saved change: the page behind shows it at once
  window.settingsChanged = function () {
    window.seRefresh().then(function () {
      var page = frame.contentDocument;
      if (!dialog.open || !page) return;
      var root = document.documentElement;
      page.documentElement.setAttribute("data-bs-theme", root.getAttribute("data-bs-theme"));
      // a new language: only the inside of the window is loaded again, on the same section
      if (page.documentElement.lang !== root.lang) {
        var section = page.querySelector("[data-section-field]");
        frame.contentWindow.location.replace(dialog.dataset.src + "?section=" + (section ? section.value : "general"));
      }
    });
  };

  function open(event) {
    event.preventDefault();
    // shown when the page inside is ready, so the sections do not appear one after another
    dialog.classList.add("is-loading");
    frame.src = dialog.dataset.src;
    dialog.showModal();
  }

  frame.addEventListener("load", function () {
    var page = frame.contentDocument;
    // the session has ended: the login page takes over the whole page
    if (!page || !page.querySelector("[data-settings-window]")) return;
    dialog.classList.remove("is-loading");
    var tab = page.querySelector('[role="tab"][aria-selected="true"]');
    if (tab) tab.focus();
  });

  function closed() {
    frame.src = "about:blank";
  }

  // on the document: the navigation is replaced when the page is refreshed
  document.addEventListener("click", function (event) {
    if (event.target.closest("[data-settings-open]")) open(event);
  });
  // closing the window asks first when the page inside has unsaved changes
  function tryClose() {
    var inside = null;
    try { inside = frame.contentWindow && frame.contentWindow.seGuard; } catch (error) { inside = null; }
    if (inside && inside.isDirty() && typeof window.seConfirmLeave === "function") {
      window.seConfirmLeave(function () { dialog.close(); });
    } else {
      dialog.close();
    }
  }
  dialog.querySelector("[data-settings-close]").addEventListener("click", tryClose);
  dialog.addEventListener("click", function (event) { if (event.target === dialog) tryClose(); });
  dialog.addEventListener("cancel", function (event) { event.preventDefault(); tryClose(); });
  dialog.addEventListener("close", closed);
})();
