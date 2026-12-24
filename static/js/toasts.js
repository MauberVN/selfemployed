/* Messages (saved, deleted, errors) float in the bottom right corner instead of pushing the page
   down. Every message goes away by itself after a few seconds, but not while the pointer or the
   keyboard focus is on it. The close button is added here:
   without the script the messages simply stay in the corner. */
(function () {
  var stack = document.querySelector("[data-toasts]");
  if (!stack) return;
  var closeLabel = stack.dataset.closeLabel || "Close";

  function remove(toast) {
    if (toast.dataset.leaving) return;
    toast.dataset.leaving = "1";
    toast.classList.add("is-leaving");
    var done = function () { toast.remove(); };
    toast.addEventListener("animationend", done, { once: true });
    setTimeout(done, 400);
  }

  stack.querySelectorAll("[data-toast]").forEach(function (toast) {
    var button = document.createElement("button");
    button.type = "button";
    button.className = "toast-close";
    button.setAttribute("aria-label", closeLabel);
    button.innerHTML = '<svg class="bi" aria-hidden="true" focusable="false"><use href="' +
      (stack.dataset.sprite || "") + '#x-lg"></use></svg>';
    button.addEventListener("click", function () { remove(toast); });
    toast.appendChild(button);

    // every message closes by itself; an error or a warning stays longer
    var seconds = toast.dataset.toast === "error" || toast.dataset.toast === "warning" ? 10 : 5;
    var timer = null;
    function start() { clearTimeout(timer); timer = setTimeout(function () { remove(toast); }, seconds * 1000); }
    function stop() { clearTimeout(timer); }
    toast.addEventListener("mouseenter", stop);
    toast.addEventListener("mouseleave", start);
    toast.addEventListener("focusin", stop);
    toast.addEventListener("focusout", start);
    start();
  });
})();
