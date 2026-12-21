/* The requirements of a new password or code phrase as a list that changes while the person
   types: a rule that is met turns green, one that is not turns red. The list is in the page
   (accounts/_rules.html); this script only switches its items. The length, the digits and the
   words are checked here, the list of commonly used passwords on the server (the page's
   data-url), because that list is too big to send to every page. The server checks everything
   again when the form is sent, so this is only a help while typing. */
(function () {
  var lists = document.querySelectorAll("[data-rules]");
  if (!lists.length) return;

  function normalize(text) {
    return text.normalize("NFKC").toLowerCase().split(/\s+/).filter(Boolean).join(" ");
  }

  lists.forEach(function (list) {
    var input = document.getElementById(list.dataset.for);
    var repeat = list.dataset.repeat ? document.getElementById(list.dataset.repeat) : null;
    if (!input) return;
    var kind = list.dataset.rules;
    var metText = list.dataset.met || "";
    var unmetText = list.dataset.unmet || "";
    var items = {};
    list.querySelectorAll("[data-rule]").forEach(function (item) { items[item.dataset.rule] = item; });
    var checkedValue = null;
    var serverAnswer = null;
    var timer = null;
    var counter = 0;

    function mark(name, state) {
      var item = items[name];
      if (!item) return;
      item.classList.toggle("is-met", state === true);
      item.classList.toggle("is-unmet", state === false);
      item.classList.toggle("is-pending", state === null);
      var status = item.querySelector("[data-status]");
      if (status) status.textContent = state === true ? metText : state === false ? unmetText : "";
      var use = item.querySelector("use");
      if (use) {
        var href = use.getAttribute("href").split("#")[0];
        use.setAttribute("href", href + "#" + (state === true ? "check-circle-fill" : state === false ? "x-circle-fill" : "circle"));
      }
    }

    function askServer(value) {
      if (!items.common) return;
      clearTimeout(timer);
      if (value === "") { serverAnswer = null; checkedValue = null; return; }
      if (value === checkedValue) return;
      mark("common", null);
      var mine = ++counter;
      timer = setTimeout(function () {
        var body = new URLSearchParams();
        body.set("password", value);
        var token = document.querySelector("[name=csrfmiddlewaretoken]");
        fetch(list.dataset.url, {
          method: "POST",
          credentials: "same-origin",
          headers: { "X-CSRFToken": token ? token.value : "", "Content-Type": "application/x-www-form-urlencoded" },
          body: body.toString(),
        }).then(function (response) { return response.json(); }).then(function (answer) {
          if (mine !== counter) return;
          checkedValue = value;
          serverAnswer = answer.common === false;
          mark("common", serverAnswer);
        }).catch(function () { /* the server will check it anyway */ });
      }, 300);
    }

    function update() {
      var value = input.value;
      if (kind === "password") {
        mark("length", value.length >= 8);
        mark("digits", value !== "" && !/^\d+$/.test(value));
        if (value === "") mark("common", false);
        else if (value === checkedValue) mark("common", serverAnswer);
        askServer(value);
      } else {
        var normal = normalize(value);
        var words = normal ? normal.split(" ") : [];
        var distinct = words.filter(function (word, index) { return words.indexOf(word) === index; });
        mark("words", distinct.length >= 3);
        mark("length", normal.length >= 16);
      }
      if (items.match) mark("match", value !== "" && !!repeat && repeat.value === value);
    }

    input.addEventListener("input", update);
    if (repeat) repeat.addEventListener("input", update);
    update();
  });
})();
