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
  var dirty = false;

  // the page inside the frame reports a saved change; the page behind is refreshed when the window closes
  window.settingsChanged = function () { dirty = true; };

  function open(event) {
    event.preventDefault();
    dirty = false;
    frame.src = dialog.dataset.src;
    dialog.showModal();
  }

  function closed() {
    frame.src = "about:blank";
    if (dirty) window.location.reload();
  }

  openers.forEach(function (link) { link.addEventListener("click", open); });
  dialog.querySelector("[data-settings-close]").addEventListener("click", function () { dialog.close(); });
  dialog.addEventListener("click", function (event) { if (event.target === dialog) dialog.close(); });
  dialog.addEventListener("close", closed);
})();
