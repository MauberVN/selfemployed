/* Leaving an edit form with unsaved changes asks first.
   A form is marked with data-guard. Its state when the page has loaded is remembered; when the
   data differs (or the page was shown again after an error) a click on a link, a send of another
   form, closing the settings window and closing the tab all ask "Leave without saving?" in a window
   of the page (the browser's own question only for closing the tab or reloading).
   window.seConfirmLeave(proceed) opens that window for other scripts; window.seGuard.isDirty()
   tells the settings window whether the page inside its frame has unsaved changes. */
(function () {
  var dialog = document.getElementById("leave-dialog");
  var pending = null;
  var leaving = false;

  window.seConfirmLeave = function (proceed) {
    // in a framed window the question is asked by the page behind: it dims and covers the whole screen
    if (window.parent !== window && window.parent.seConfirmLeave) {
      window.parent.seConfirmLeave(function () { leaving = true; proceed(); });
      return;
    }
    if (!dialog || typeof dialog.showModal !== "function") { proceed(); return; }
    pending = proceed;
    dialog.showModal();
    var stay = dialog.querySelector("[data-leave-stay]");
    if (stay) stay.focus();
  };
  if (dialog) {
    dialog.addEventListener("click", function (event) {
      if (event.target === dialog) dialog.close();
    });
    dialog.querySelector("[data-leave-stay]").addEventListener("click", function () { pending = null; dialog.close(); });
    dialog.querySelector("[data-leave-go]").addEventListener("click", function () {
      var proceed = pending;
      pending = null;
      leaving = true;
      dialog.close();
      if (proceed) proceed();
    });
    dialog.addEventListener("close", function () { pending = null; });
  }

  var forms = Array.prototype.slice.call(document.querySelectorAll("form[data-guard]"));
  if (!forms.length) return;

  function snapshot(form) {
    var parts = [];
    new FormData(form).forEach(function (value, key) {
      if (key === "csrfmiddlewaretoken") return;
      parts.push(key + "=" + (typeof value === "string" ? value : value.name + ":" + value.size));
    });
    return parts.join("&");
  }

  var baseline = new Map();
  var forced = new Set();
  function remember() {
    forms.forEach(function (form) {
      baseline.set(form, snapshot(form));
      // a page shown again after an error still holds what the person typed and did not save
      if (form.querySelector(".is-invalid, .field-error")) forced.add(form);
    });
  }
  if (document.readyState === "complete") remember();
  else window.addEventListener("load", remember);

  function isDirty() {
    return forms.some(function (form) {
      return !form.dataset.submitted && (forced.has(form) || (baseline.has(form) && snapshot(form) !== baseline.get(form)));
    });
  }
  window.seGuard = { isDirty: isDirty };

  forms.forEach(function (form) {
    form.addEventListener("submit", function () { form.dataset.submitted = "1"; });
  });

  document.addEventListener("click", function (event) {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    var link = event.target.closest("a[href]");
    if (!link || link.target === "_blank" || link.hasAttribute("download") || link.hasAttribute("data-settings-open") || link.hasAttribute("data-modal")) return;
    var href = link.getAttribute("href");
    if (!href || href.charAt(0) === "#" || /^javascript:/i.test(href)) return;
    if (!isDirty()) return;
    event.preventDefault();
    // a link inside a window leads the whole page (target "_top"), also after the question
    var where = link.target === "_top" ? window.top : window;
    window.seConfirmLeave(function () { where.location.href = link.href; });
  }, true);

  document.addEventListener("submit", function (event) {
    var sender = event.target;
    if (forms.indexOf(sender) !== -1 || !isDirty()) return;
    event.preventDefault();
    window.seConfirmLeave(function () { sender.submit(); });
  }, true);

  window.addEventListener("beforeunload", function (event) {
    if (leaving || !isDirty()) return;
    event.preventDefault();
    event.returnValue = "";
  });
})();
