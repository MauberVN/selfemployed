/* A "Show / Hide" button next to long secrets (the code phrase, the new password on the recovery
   page): they are typed blind, and a typo in a phrase that cannot be recovered is costly.
   Progressive enhancement: without scripts the field simply stays hidden.
   The labels come from the page (data-label-show / data-label-hide), so they are translated. */
(function () {
  document.querySelectorAll("input[data-reveal]").forEach(function (input) {
    var show = input.getAttribute("data-label-show") || "Show";
    var hide = input.getAttribute("data-label-hide") || "Hide";
    var group = document.createElement("div");
    group.className = "input-group";
    input.parentNode.insertBefore(group, input);
    group.appendChild(input);
    var button = document.createElement("button");
    button.type = "button";
    button.className = "btn btn-outline-secondary";
    button.textContent = show;
    if (input.id) button.setAttribute("aria-controls", input.id);
    group.appendChild(button);
    button.addEventListener("click", function () {
      var visible = input.type === "text";
      input.type = visible ? "password" : "text";
      button.textContent = visible ? show : hide;
    });
  });
})();
