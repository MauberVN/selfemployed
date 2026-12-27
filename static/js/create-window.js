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

  // The order window keeps one size, that of the form with a chosen client, closed dates and one
  // line; whatever is opened or added later scrolls inside it.
  function sizeOrder(doc, main) {
    var client = doc.getElementById("new-client");
    var extra = Array.prototype.slice.call(doc.querySelectorAll("#item-rows .item-row"))
      .filter(function (row) { return !row.hidden; }).slice(1);
    if (client && !client.hidden) extra.push(client);
    var open = Array.prototype.slice.call(doc.querySelectorAll("details[open]"));
    extra.forEach(function (node) { node.hidden = true; });
    open.forEach(function (node) { node.open = false; });
    frame.style.height = main.scrollHeight + "px";
    extra.forEach(function (node) { node.hidden = false; });
    open.forEach(function (node) { node.open = true; });
  }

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
    // the window is shown when its page is ready and measured: nothing moves in front of the eyes
    dialog.classList.add("is-loading");
    dialog.showModal();
  });

  frame.addEventListener("load", function () {
    var doc = frame.contentDocument;
    var main = doc && doc.querySelector("main");
    // the session has ended: the login page takes over the whole page, no window is shown
    if (!main || doc.body.classList.contains("auth-page")) return;
    var isOrder = dialog.dataset.kind === "order";
    if (isOrder) sizeOrder(doc, main);
    else if (window.ResizeObserver) new frame.contentWindow.ResizeObserver(fit).observe(main);
    if (!isOrder) new frame.contentWindow.MutationObserver(fit).observe(doc.body, { subtree: true, attributes: true, attributeFilter: ["open"] });
    // something was saved without closing the window: the page behind is out of date
    if (doc.documentElement.hasAttribute("data-saved")) stale = true;
    if (!isOrder) fit();
    dialog.classList.remove("is-loading");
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

  // the form was saved: stay (and refresh in place) or go to the page of the result
  window.seDone = function (target) {
    if (target && new URL(target, window.location.href).pathname !== window.location.pathname) {
      window.location.assign(target);
      return;
    }
    stale = true;
    dialog.close();
  };

  // the "saved" message waits on the server for the next page: it is fetched and shown at once
  function showMessages() {
    fetch(window.location.href, { credentials: "same-origin" }).then(function (response) {
      return response.text();
    }).then(function (html) {
      var box = new DOMParser().parseFromString(html, "text/html").querySelector("[data-toasts]");
      if (box && window.seShowToasts) window.seShowToasts(box);
    });
  }

  dialog.querySelector("[data-create-close]").addEventListener("click", close);
  dialog.addEventListener("cancel", function (event) { event.preventDefault(); close(); });
  dialog.addEventListener("click", function (event) { if (event.target === dialog) close(); });
  dialog.addEventListener("close", function () { frame.contentWindow.location.replace("about:blank");
    if (!stale) return;
    stale = false;
    // the calendar takes the new order by itself: nothing on the page is drawn anew
    var calendar = window.seCalendar;
    if (dialog.dataset.kind === "order" && calendar && calendar.el.isConnected) {
      calendar.refetchEvents();
      showMessages();
    } else window.seRefresh();
  });
})();
