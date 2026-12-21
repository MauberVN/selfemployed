/* Styled drop-down lists.
   Every <select class="form-select"> is replaced by a button that opens a list drawn by the page
   (the list of a native <select> cannot be styled). The native <select> stays in the page, hidden,
   and remains the one source of truth: it is what the form sends, what the other scripts read and
   what they listen to ("change" is dispatched on it). A value or options changed by a script are
   picked up. Without this script the native list is used. Keys: Enter, Space and the arrows open
   the list, the arrows and a typed letter move, Enter chooses, Escape closes. */
(function () {
  var counter = 0;
  var openList = null;

  function closeOpen() {
    if (openList) openList.close(false);
  }

  function enhance(select) {
    if (select.dataset.enhanced || select.multiple || select.closest("template")) return;
    select.dataset.enhanced = "1";
    counter += 1;
    var uid = "sel" + counter;

    var wrap = document.createElement("div");
    wrap.className = "sel" + (select.classList.contains("form-select-sm") ? " sel-sm" : "");
    var button = document.createElement("button");
    button.type = "button";
    button.className = "sel-button form-select" + (select.classList.contains("form-select-sm") ? " form-select-sm" : "");
    button.setAttribute("aria-haspopup", "listbox");
    button.setAttribute("aria-expanded", "false");
    var text = document.createElement("span");
    text.className = "sel-text";
    text.id = uid + "-text";
    button.appendChild(text);
    var list = document.createElement("ul");
    list.className = "sel-list";
    list.id = uid + "-list";
    list.setAttribute("role", "listbox");
    list.tabIndex = -1;
    list.hidden = true;
    button.setAttribute("aria-controls", list.id);

    select.parentNode.insertBefore(wrap, select);
    wrap.appendChild(select);
    wrap.appendChild(button);
    wrap.appendChild(list);
    select.classList.add("sel-native");
    select.tabIndex = -1;
    select.setAttribute("aria-hidden", "true");

    var label = select.id ? document.querySelector('label[for="' + select.id + '"]') : null;
    if (label) {
      if (!label.id) label.id = uid + "-label";
      button.setAttribute("aria-labelledby", label.id + " " + text.id);
    } else if (select.getAttribute("aria-label")) {
      button.setAttribute("aria-label", select.getAttribute("aria-label"));
    }
    ["aria-describedby", "aria-invalid"].forEach(function (name) {
      if (select.hasAttribute(name)) button.setAttribute(name, select.getAttribute(name));
    });

    var items = [];
    var active = -1;
    var typed = "";
    var typedAt = 0;

    function build() {
      list.textContent = "";
      items = [];
      Array.prototype.forEach.call(select.options, function (option, index) {
        var item = document.createElement("li");
        item.className = "sel-option";
        item.setAttribute("role", "option");
        item.id = uid + "-o" + index;
        item.textContent = option.textContent;
        item.dataset.index = String(index);
        if (option.disabled) item.setAttribute("aria-disabled", "true");
        list.appendChild(item);
        items.push(item);
      });
      // invisible copies of all options give the button the width of the longest one
      button.querySelectorAll(".sel-size").forEach(function (node) { node.remove(); });
      Array.prototype.forEach.call(select.options, function (option) {
        var size = document.createElement("span");
        size.className = "sel-size";
        size.setAttribute("aria-hidden", "true");
        size.textContent = option.textContent;
        button.appendChild(size);
      });
      sync();
    }

    function sync() {
      var option = select.options[select.selectedIndex];
      text.textContent = option ? option.textContent : "";
      button.classList.toggle("sel-placeholder", !!option && option.value === "" && select.required);
      button.disabled = select.disabled;
      button.classList.toggle("is-invalid", select.classList.contains("is-invalid"));
      items.forEach(function (item, index) {
        var on = index === select.selectedIndex;
        item.setAttribute("aria-selected", on ? "true" : "false");
        item.classList.toggle("is-selected", on);
      });
    }

    function highlight(index) {
      if (!items.length) return;
      index = Math.max(0, Math.min(items.length - 1, index));
      items.forEach(function (item) { item.classList.remove("is-active"); });
      active = index;
      items[index].classList.add("is-active");
      list.setAttribute("aria-activedescendant", items[index].id);
      items[index].scrollIntoView({ block: "nearest" });
    }

    function place() {
      var rect = button.getBoundingClientRect();
      var below = window.innerHeight - rect.bottom;
      var height = Math.min(list.scrollHeight, 288);
      var up = below < height + 8 && rect.top > below;
      list.style.minWidth = rect.width + "px";
      list.style.left = rect.left + "px";
      list.style.maxHeight = Math.max(120, Math.min(288, (up ? rect.top : below) - 12)) + "px";
      if (up) { list.style.top = "auto"; list.style.bottom = (window.innerHeight - rect.top + 4) + "px"; }
      else { list.style.bottom = "auto"; list.style.top = (rect.bottom + 4) + "px"; }
    }

    var api = {
      close: function (focus) {
        if (list.hidden) return;
        list.hidden = true;
        button.setAttribute("aria-expanded", "false");
        document.removeEventListener("pointerdown", outside, true);
        window.removeEventListener("resize", closeOpen);
        window.removeEventListener("scroll", onScroll, true);
        if (openList === api) openList = null;
        if (focus) button.focus();
      },
    };

    function outside(event) {
      if (!wrap.contains(event.target)) api.close(false);
    }
    function onScroll(event) {
      if (!list.contains(event.target)) api.close(false);
    }

    function open() {
      if (select.disabled || !list.hidden) return;
      closeOpen();
      list.hidden = false;
      button.setAttribute("aria-expanded", "true");
      place();
      highlight(Math.max(0, select.selectedIndex));
      openList = api;
      document.addEventListener("pointerdown", outside, true);
      window.addEventListener("resize", closeOpen);
      window.addEventListener("scroll", onScroll, true);
    }

    function choose(index) {
      var option = select.options[index];
      if (!option || option.disabled) return;
      var changed = select.selectedIndex !== index;
      select.selectedIndex = index;
      sync();
      api.close(true);
      if (changed) {
        select.dispatchEvent(new Event("input", { bubbles: true }));
        select.dispatchEvent(new Event("change", { bubbles: true }));
      }
    }

    button.addEventListener("click", function () { if (list.hidden) open(); else api.close(true); });
    list.addEventListener("mousedown", function (event) { event.preventDefault(); });
    list.addEventListener("click", function (event) {
      var item = event.target.closest(".sel-option");
      if (item) choose(parseInt(item.dataset.index, 10));
    });
    list.addEventListener("mousemove", function (event) {
      var item = event.target.closest(".sel-option");
      if (item) highlight(parseInt(item.dataset.index, 10));
    });

    button.addEventListener("keydown", function (event) {
      var key = event.key;
      if (list.hidden) {
        if (key === "ArrowDown" || key === "ArrowUp" || key === "Enter" || key === " ") {
          event.preventDefault();
          open();
        } else if (key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey) {
          typeAhead(key, true);
        }
        return;
      }
      if (key === "ArrowDown") { event.preventDefault(); highlight(active + 1); }
      else if (key === "ArrowUp") { event.preventDefault(); highlight(active - 1); }
      else if (key === "Home") { event.preventDefault(); highlight(0); }
      else if (key === "End") { event.preventDefault(); highlight(items.length - 1); }
      else if (key === "Enter" || key === " ") { event.preventDefault(); choose(active); }
      else if (key === "Escape") { event.preventDefault(); event.stopPropagation(); api.close(true); }
      else if (key === "Tab") { api.close(false); }
      else if (key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey) { typeAhead(key, false); }
    });

    function typeAhead(char, direct) {
      var now = Date.now();
      typed = now - typedAt > 700 ? char.toLowerCase() : typed + char.toLowerCase();
      typedAt = now;
      var from = direct ? select.selectedIndex + 1 : active + 1;
      for (var step = 0; step < items.length; step += 1) {
        var index = (from + step) % items.length;
        if (items[index].textContent.trim().toLowerCase().indexOf(typed) === 0) {
          if (direct) choose(index); else highlight(index);
          return;
        }
      }
    }

    // a value set by a script (the date window does it) and a changed list of options are picked up
    ["value", "selectedIndex"].forEach(function (name) {
      var descriptor = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, name);
      Object.defineProperty(select, name, {
        configurable: true,
        get: function () { return descriptor.get.call(select); },
        set: function (value) { descriptor.set.call(select, value); sync(); },
      });
    });
    select.addEventListener("change", sync);
    new MutationObserver(function () { build(); }).observe(select, { childList: true });
    new MutationObserver(sync).observe(select, { attributes: true, attributeFilter: ["disabled", "class"] });
    select.focus = function () { button.focus(); };
    if (select.hasAttribute("autofocus")) button.setAttribute("autofocus", "");
    if (select.form) select.form.addEventListener("reset", function () { setTimeout(sync, 0); });
    build();
    if (select.hasAttribute("autofocus")) button.focus();
  }

  function scan(root) {
    if (root.nodeType !== 1) return;
    if (root.matches && root.matches("select.form-select")) enhance(root);
    root.querySelectorAll && root.querySelectorAll("select.form-select").forEach(enhance);
  }

  scan(document.body);
  new MutationObserver(function (records) {
    records.forEach(function (record) { record.addedNodes.forEach(scan); });
  }).observe(document.body, { childList: true, subtree: true });
})();
