/* Runs on pages shown inside the settings window (an <iframe> of the same site).
   A saved change (a green message on the page) means the page behind the window is out of date:
   the window is told, and reloads the page when it closes. A changed interface language is
   applied at once. */
(function () {
  if (window.parent === window) return;
  var parent = window.parent;
  try {
    if (document.querySelector(".alert-success") && typeof parent.settingsChanged === "function") {
      parent.settingsChanged();
    }
    if (parent.document.documentElement.lang !== document.documentElement.lang) {
      parent.location.reload();
    }
  } catch (error) {
    /* the parent is not reachable: nothing to tell */
  }
})();
