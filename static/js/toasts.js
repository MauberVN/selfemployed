/* Messages (saved, deleted, errors) float in the bottom right corner of the page: they slide in
   from beyond the right edge of the screen and leave back the same way. Every message goes away
   by itself after a few seconds, but not while the pointer or the keyboard focus is on it. The
   close button is added here: without the script the messages simply stay in the corner.

   A window (<dialog>) covers everything under it, so while one is open the stack is moved into
   it (its place on the screen stays the same). Pages shown inside a window hand their messages
   over to this page (static/js/embedded.js -> window.seShowToasts). */
(function () {
  // inside a window the messages belong to the page behind
  if (window.parent !== window) return;

  function stack() { return document.querySelector("[data-toasts]"); }

  // the corner of the page, above the window that is open (if any)
  function place() {
    var box = stack();
    if (!box) return;
    var open = document.querySelectorAll("dialog[open]");
    var home = open.length ? open[open.length - 1] : document.body;
    if (box.parentNode !== home) home.appendChild(box);
  }

  function remove(toast) {
    if (toast.dataset.leaving) return;
    toast.dataset.leaving = "1";
    toast.classList.add("is-leaving");
    var done = function () { toast.remove(); };
    toast.addEventListener("animationend", done, { once: true });
    setTimeout(done, 400);
  }

  function start() {
    var box = stack();
    if (!box) return;
    box.querySelectorAll("[data-toast]:not([data-ready])").forEach(function (toast) {
      toast.dataset.ready = "1";
      var button = document.createElement("button");
      button.type = "button";
      button.className = "toast-close";
      button.setAttribute("aria-label", box.dataset.closeLabel || "Close");
      button.innerHTML = '<svg class="bi" aria-hidden="true" focusable="false"><use href="' +
        (box.dataset.sprite || "") + '#x-lg"></use></svg>';
      button.addEventListener("click", function () { remove(toast); });
      toast.appendChild(button);
      // the entrance plays once: moving the stack into a window must not repeat it
      toast.addEventListener("animationend", function () { toast.classList.add("is-shown"); }, { once: true });

      // every message closes by itself; an error or a warning stays longer
      var seconds = toast.dataset.toast === "error" || toast.dataset.toast === "warning" ? 10 : 5;
      var timer = null;
      function run() { clearTimeout(timer); timer = setTimeout(function () { remove(toast); }, seconds * 1000); }
      function stop() { clearTimeout(timer); }
      toast.addEventListener("mouseenter", stop);
      toast.addEventListener("mouseleave", run);
      toast.addEventListener("focusin", stop);
      toast.addEventListener("focusout", run);
      run();
    });
    place();
  }

  // the messages of a page shown in a window
  window.seShowToasts = function (from) {
    var box = stack();
    if (!box) {
      box = document.importNode(from, false);
      document.body.appendChild(box);
    }
    Array.prototype.forEach.call(from.querySelectorAll("[data-toast]"), function (toast) {
      box.appendChild(document.importNode(toast, true));
    });
    start();
  };

  if (!window.seToastsWatching) {
    window.seToastsWatching = true;
    // "close" does not bubble: it is caught on the way down
    document.addEventListener("close", place, true);
    new MutationObserver(function (records) {
      if (records.some(function (record) { return record.attributeName === "open" && record.target.tagName === "DIALOG"; })) place();
    }).observe(document.body, { subtree: true, attributes: true, attributeFilter: ["open"] });
  }
  window.seStartToasts = start;
  start();
})();
