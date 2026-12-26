/* A link with data-modal opens its page as a window over the current one: the part marked
   data-modal-content is loaded into the dialog. Without this script (or if loading fails) the
   link is an ordinary link to the page. A required choice that was not made turns red. */
(function () {
  function checkChoice(form) {
    form.noValidate = true;
    form.addEventListener("submit", function (event) {
      var radios = Array.prototype.slice.call(form.querySelectorAll('input[type="radio"][required]:not(:disabled)'));
      if (!radios.length || radios.some(function (radio) { return radio.checked; })) return;
      event.preventDefault();
      radios.forEach(function (radio) { radio.classList.add("is-invalid"); });
      radios[0].focus();
    });
    form.addEventListener("change", function () {
      form.querySelectorAll(".is-invalid").forEach(function (field) { field.classList.remove("is-invalid"); });
    });
  }
  document.querySelectorAll("[data-modal-content] form").forEach(checkChoice);

  var dialog = document.getElementById("delete-dialog");
  if (!dialog || typeof dialog.showModal !== "function") return;
  var box = dialog.firstElementChild;

  document.addEventListener("click", function (event) {
    var link = event.target.closest("a[data-modal]");
    if (!link || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey) return;
    event.preventDefault();
    // inside the edit window the question is asked by the page behind, over everything
    if (window.parent !== window && window.parent.seOpenModal) window.parent.seOpenModal(link.href);
    else open(link.href);
  });

  function open(href) {
    fetch(href, { credentials: "same-origin" }).then(function (response) {
      // sent elsewhere: the session has ended; reloading leads to the login page and back here
      if (response.redirected) { window.location.reload(); return new Promise(function () {}); }
      if (!response.ok) throw new Error("no page");
      return response.text();
    }).then(function (html) {
      var content = new DOMParser().parseFromString(html, "text/html").querySelector("[data-modal-content]");
      if (!content) throw new Error("no content");
      dialog.classList.toggle("is-small", content.hasAttribute("data-modal-small"));
      box.textContent = "";
      box.appendChild(document.adoptNode(content));
      var form = content.querySelector("form");
      if (form) {
        if (!form.hasAttribute("action")) form.setAttribute("action", href);
        checkChoice(form);
      }
      var cancel = null;
      // a window with a choice has no "cancel": Escape or a click outside closes it
      if (!content.hasAttribute("data-no-cancel")) {
        cancel = document.createElement("button");
        cancel.type = "button";
        cancel.className = "btn btn-outline-primary";
        cancel.textContent = dialog.dataset.cancel;
        cancel.addEventListener("click", function () { dialog.close(); });
        (content.querySelector(".form-actions") || content).appendChild(cancel);
      }
      dialog.showModal();
      if (cancel) cancel.focus();
    }).catch(function () { window.location.href = href; });
  }
  window.seOpenModal = open;
  dialog.addEventListener("click", function (event) {
    if (event.target === dialog) dialog.close();
  });
})();
