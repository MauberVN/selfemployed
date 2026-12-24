/* Runs on pages shown inside the settings window (an <iframe> of the same site).
   A saved change (a green message on the page) means the page behind the window is out of date:
   the window is told and brings that page up to date at once. */
(function () {
  if (window.parent === window) return;
  var parent = window.parent;
  try {
    if (document.querySelector(".alert-success") && typeof parent.settingsChanged === "function") {
      parent.settingsChanged();
    }
  } catch (error) {
    /* the parent is not reachable: nothing to tell */
  }
})();
