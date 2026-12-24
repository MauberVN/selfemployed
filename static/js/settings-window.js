/* The Settings button of the navigation opens the settings in a window over the current page.
   The window is a <dialog> with an <iframe>: the settings pages (and their forms, redirects and
   file download) work in it exactly as they do on a page of their own. The frame is loaded when
   the window opens, so it always shows the current state. Without this script (or without
   <dialog>) the button is an ordinary link to the settings page. */
(function () {
  var dialog = document.getElementById("settings-dialog");
  var openers = document.querySelectorAll("[data-settings-open]");
  if (!dialog || typeof dialog.showModal !== "function" || !openers.length) return;
  var frame = dialog.querySelector("iframe");

  // the page inside the frame reports a saved change: the page behind is loaded again at once and
  // the window opens again on the same section, with the confirmation message if there was one
  window.settingsChanged = function () {
    var page = frame.contentWindow;
    var section = page.document.querySelector("[data-section-field]");
    var toasts = page.document.querySelector("[data-toasts]");
    sessionStorage.setItem("se-settings", section ? section.value : "general");
    if (toasts) sessionStorage.setItem("se-toasts", toasts.outerHTML);
    window.location.reload();
  };

  function open(event, section) {
    event.preventDefault();
    frame.src = dialog.dataset.src + (section ? "?section=" + encodeURIComponent(section) : "");
    dialog.showModal();
  }

  function closed() {
    frame.src = "about:blank";
  }

  openers.forEach(function (link) { link.addEventListener("click", open); });
  // reopened after a setting has been changed
  var section = sessionStorage.getItem("se-settings");
  var toasts = sessionStorage.getItem("se-toasts");
  sessionStorage.removeItem("se-settings");
  sessionStorage.removeItem("se-toasts");
  if (toasts) document.body.insertAdjacentHTML("beforeend", toasts);  // toasts.js runs after this
  if (section) open(new Event("click"), section);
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
