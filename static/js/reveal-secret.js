/* An eye button next to every password field: it shows the typed text and hides it again.
   Long secrets (the code phrase, a new password) are typed blind, and a typo in a phrase that
   cannot be recovered is costly. Progressive enhancement: without the script the field simply
   stays hidden. The labels and the icons come from the attributes of this script's tag in the
   page, so they are translated. */
(function () {
  var tag = document.currentScript;
  var show = (tag && tag.dataset.labelShow) || "Show";
  var hide = (tag && tag.dataset.labelHide) || "Hide";
  var sprite = (tag && tag.dataset.sprite) || "";

  function icon(name) {
    return '<svg class="bi" aria-hidden="true" focusable="false"><use href="' + sprite + "#" + name + '"></use></svg>';
  }

  function enhance(input) {
    if (input.dataset.revealDone) return;
    input.dataset.revealDone = "1";
    var group = document.createElement("div");
    group.className = "input-group reveal-group";
    input.parentNode.insertBefore(group, input);
    group.appendChild(input);
    var button = document.createElement("button");
    button.type = "button";
    button.className = "btn btn-outline-secondary reveal-button";
    button.innerHTML = icon("eye");
    button.setAttribute("aria-label", show);
    button.title = show;
    button.setAttribute("aria-pressed", "false");
    if (input.id) button.setAttribute("aria-controls", input.id);
    group.appendChild(button);
    button.addEventListener("click", function () {
      var visible = input.type === "text";
      input.type = visible ? "password" : "text";
      button.innerHTML = icon(visible ? "eye" : "eye-slash");
      button.setAttribute("aria-label", visible ? show : hide);
      button.title = visible ? show : hide;
      button.setAttribute("aria-pressed", visible ? "false" : "true");
    });
  }

  function scan(root) {
    if (root.nodeType !== 1) return;
    if (root.matches && root.matches("input[type=password]")) enhance(root);
    root.querySelectorAll && root.querySelectorAll("input[type=password]").forEach(enhance);
  }

  scan(document.body);
  new MutationObserver(function (records) {
    records.forEach(function (record) { record.addedNodes.forEach(scan); });
  }).observe(document.body, { childList: true, subtree: true });
})();
