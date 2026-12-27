/* After a change made in a window the page behind is brought up to date in place, without a
   reload, so nothing blinks: the navigation and the content are replaced by fresh ones and the
   scripts of the content are run again. The windows themselves stay open. */
(function () {
  // these listen on the document or own a window of the frame page: they must run only once
  var ONCE = /(refresh|create-window|settings-window|modal-page|unsaved-guard|select|toasts|reveal-secret|input-filter|form-focus|bootstrap\.bundle\.min)\.js/;

  window.seRefresh = function () {
    return fetch(window.location.href, { credentials: "same-origin" }).then(function (response) {
      if (!response.ok || response.redirected) throw new Error("no page");
      return response.text();
    }).then(function (html) {
      function swap() {
      var fresh = new DOMParser().parseFromString(html, "text/html");
      ["lang", "data-bs-theme"].forEach(function (name) {
        document.documentElement.setAttribute(name, fresh.documentElement.getAttribute(name));
      });
      document.title = fresh.title;
      // the fixed texts of the windows (they change with the language)
      ["#leave-title", "#leave-dialog p", "[data-leave-go]", "[data-leave-stay]", "#settings-dialog-title"]
        .forEach(function (selector) {
          var from = fresh.querySelector(selector), to = document.querySelector(selector);
          if (from && to) to.textContent = from.textContent;
        });
      document.getElementById("delete-dialog").dataset.cancel = fresh.getElementById("delete-dialog").dataset.cancel;
      ["nav.app-navbar", "#content"].forEach(function (selector) {
        var from = fresh.querySelector(selector), to = document.querySelector(selector);
        if (from && to) to.replaceWith(document.adoptNode(from));
      });
      var toasts = fresh.querySelector("[data-toasts]");
      if (toasts) {
        var old = document.querySelector("[data-toasts]");
        if (old) old.remove();
        document.body.appendChild(document.adoptNode(toasts));
        if (window.seStartToasts) window.seStartToasts();
      }
      var loading = [];
      fresh.querySelectorAll("script[src]").forEach(function (script) {
        var src = script.getAttribute("src");
        if (ONCE.test(src)) return;
        var again = document.createElement("script");
        again.src = src;
        again.async = false;  // in the order of the page
        loading.push(new Promise(function (done) {
          again.onload = again.onerror = function () { again.remove(); done(); };
        }));
        document.body.appendChild(again);
      });
      // a moment for the scripts to draw what they draw (timers run while the old picture is held)
      return Promise.all(loading).then(function () {
        return new Promise(function (done) { window.setTimeout(done, 60); });
      });
      }
      // the old picture stays on the screen until the new page is ready
      if (!document.startViewTransition) return swap();
      return document.startViewTransition(swap).updateCallbackDone;
    }).catch(function () { window.location.reload(); });
  };
})();
