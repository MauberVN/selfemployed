/* The "add" forms in a window over the page: a link with data-create opens its address in an
   <iframe> inside a <dialog>. The form itself, its scripts and the server checks are the usual
   ones; after saving, the framed answer sends the whole page to the result (dialog-done.js).
   Closing the window with unsaved input asks first. */
(function () {
  var dialog = document.getElementById("create-dialog");
  if (!dialog || typeof dialog.showModal !== "function") return;
  var frame = dialog.querySelector("iframe");
  var title = dialog.querySelector("h2");

  var stale = false;

  // the window is as high as the form in it
  function fit() {
    var main = frame.contentDocument && frame.contentDocument.querySelector("main");
    if (!main || !dialog.open) return;
    // a window opened inside the form (the date picker) needs room too
    var inner = frame.contentDocument.querySelector("dialog[open]");
    frame.style.height = Math.max(main.scrollHeight, inner ? inner.scrollHeight + 32 : 0) + "px";
  }

  document.addEventListener("click", function (event) {
    var link = event.target.closest("a[data-create]");
    if (!link || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    dialog.dataset.kind = link.dataset.create;
    title.textContent = link.dataset.title;
    frame.title = link.dataset.title;
    frame.style.height = "";
    frame.contentWindow.location.replace(link.href);
    dialog.showModal();
  });

  frame.addEventListener("load", function () {
    var doc = frame.contentDocument;
    var main = doc && doc.querySelector("main");
    if (!main) return;
    if (window.ResizeObserver) new frame.contentWindow.ResizeObserver(fit).observe(main);
    new frame.contentWindow.MutationObserver(fit).observe(doc.body, { subtree: true, attributes: true, attributeFilter: ["open"] });
    // something was saved without closing the window: the page behind is out of date
    if (doc.querySelector(".alert-success")) stale = true;
    fit();
    var first = main.querySelector("input:not([type=hidden]), select, textarea");
    if (first) first.focus();
    doc.addEventListener("keydown", function (event) {
      if (event.key !== "Escape" || event.defaultPrevented || doc.querySelector("dialog[open]")) return;
      event.preventDefault();
      close();
    });
  });

  function close() {
    var page = frame.contentWindow;
    var finish = function () { dialog.close(); };
    // the form inside knows whether something typed would be lost (static/js/unsaved-guard.js)
    if (page && page.seGuard && page.seGuard.isDirty()) page.seConfirmLeave(finish);
    else finish();
  }

  dialog.querySelector("[data-create-close]").addEventListener("click", close);
  dialog.addEventListener("cancel", function (event) { event.preventDefault(); close(); });
  dialog.addEventListener("click", function (event) { if (event.target === dialog) close(); });
  dialog.addEventListener("close", function () { frame.contentWindow.location.replace("about:blank");
    if (stale) window.location.reload();
  });
})();
