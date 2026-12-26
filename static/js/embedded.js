/* Runs on pages shown inside a window (an <iframe> of the same site): the settings and the
   "add" / "edit" forms.
   - A saved change (a green message) means the page behind is out of date: it is told.
   - Messages belong to the page behind, not to the window: they are handed over.
   - A link leads the whole page there, not the inside of the small window. */
(function () {
  if (window.parent === window) return;
  var parent = window.parent;
  try {
    var saved = !!document.querySelector(".alert-success");
    if (saved) document.documentElement.setAttribute("data-saved", "1");
    var toasts = document.querySelector("[data-toasts]");
    if (toasts && typeof parent.seShowToasts === "function") {
      parent.seShowToasts(toasts);
      toasts.remove();
    }
    if (saved && typeof parent.settingsChanged === "function") parent.settingsChanged();
  } catch (error) {
    /* the parent is not reachable: nothing to tell */
  }
  document.querySelectorAll("a[href]").forEach(function (link) {
    var href = link.getAttribute("href");
    if (href.charAt(0) !== "#" && !link.hasAttribute("data-modal") && !link.hasAttribute("data-create")) {
      link.target = "_top";
    }
  });
})();
