/* Under a new password: a strength bar and one line saying what is still missing; under a new
   code phrase: the line. The list of commonly used passwords lives on the server (data-url). The
   server checks everything again when the form is sent. Two different values of a field and its
   repetition turn both red on "save", without sending the form. */
(function () {
  function normalize(text) {
    return text.normalize("NFKC").toLowerCase().split(/\s+/).filter(Boolean).join(" ");
  }

  // 0..100: the length gives up to 64, every kind of character 9 more
  function score(value) {
    var kinds = [/\p{Ll}/u, /\p{Lu}/u, /\d/, /[^\p{L}\d]/u].filter(function (re) { return re.test(value); }).length;
    return Math.min(value.length, 16) * 4 + (value ? kinds * 9 : 0);
  }

  document.querySelectorAll("[data-rules]").forEach(function (box) {
    var input = document.getElementById(box.dataset.for);
    var repeat = box.dataset.repeat ? document.getElementById(box.dataset.repeat) : null;
    if (!input) return;
    var data = box.dataset;
    var hint = box.querySelector(".rules-hint");
    var bar = box.querySelector(".strength");
    var initial = hint.textContent;
    var common = {};
    var timer = null;

    // the three plural forms come from the server, separated by "|"
    function plural(forms, n) {
      var kind = new Intl.PluralRules(document.documentElement.lang || "ru").select(n);
      return forms.split("|")[kind === "one" ? 0 : kind === "few" ? 1 : 2].replace("{n}", n);
    }

    // the line names ONE thing at a time: the first that is still missing
    function show() {
      var value = input.value;
      var missing = "";
      var isCommon = false;
      var level = "";
      if (data.rules === "password") {
        isCommon = common[value] === true;
        if (value.length < 8) missing = plural(data.chars, 8 - value.length);
        else if (/^\d*$/.test(value)) missing = data.digits;
        // the bar does not depend on the list of common passwords, so it does not jump while typing
        var points = score(value);
        if (value.length < 8 || /^\d*$/.test(value)) points = Math.min(points, 40);
        // a commonly used password is as weak as a password can be, whatever it is made of
        if (isCommon) points = 5;
        bar.firstElementChild.style.width = points + "%";
        bar.setAttribute("aria-valuenow", String(points));
        level = box.dataset.level = points < 45 ? "weak" : points < 75 ? "medium" : "strong";
      } else {
        var normal = normalize(value);
        var words = normal ? normal.split(" ") : [];
        var distinct = words.filter(function (word, i) { return words.indexOf(word) === i; }).length;
        if (distinct < 3) missing = plural(data.words, 3 - distinct);
        else if (normal.length < 16) missing = plural(data.chars, 16 - normal.length);
      }
      box.classList.toggle("is-ok", level === "strong" && !missing && !isCommon);
      hint.textContent = value === "" ? initial
        : missing ? missing
        : isCommon ? data.common
        : data.rules !== "password" ? data.okPhrase
        : level === "strong" ? data.strong : level === "medium" ? data.good : data.okPassword;
    }

    function ask() {
      clearTimeout(timer);
      var value = input.value;
      if (data.rules !== "password" || !value || value in common) return;
      timer = setTimeout(function () {
        var token = document.querySelector("[name=csrfmiddlewaretoken]");
        fetch(data.url, {
          method: "POST",
          credentials: "same-origin",
          headers: { "X-CSRFToken": token ? token.value : "", "Content-Type": "application/x-www-form-urlencoded" },
          body: new URLSearchParams({ password: value }).toString(),
        }).then(function (response) { return response.json(); }).then(function (answer) {
          common[value] = answer.common === true;
          show();
        }).catch(function () { /* the server will check it anyway */ });
      }, 300);
    }

    input.addEventListener("input", function () { show(); ask(); });

    if (repeat && input.form) {
      var mark = function (on) {
        [input, repeat].forEach(function (field) { field.classList.toggle("is-invalid", on); });
      };
      // registered before the unsaved-changes guard, so a refused form stays "not sent"
      input.form.addEventListener("submit", function (event) {
        if (input.value && repeat.value && input.value !== repeat.value) {
          event.preventDefault();
          event.stopImmediatePropagation();
          mark(true);
          repeat.focus();
        }
      });
      [input, repeat].forEach(function (field) { field.addEventListener("input", function () { mark(false); }); });
    }
  });
})();

/* A form with a new password or phrase is not sent while a field is empty: the empty fields turn
   red and everything that was typed stays (the server never sends passwords back). */
(function () {
  var forms = [];
  document.querySelectorAll("[data-rules]").forEach(function (box) {
    var input = document.getElementById(box.dataset.for);
    if (input && input.form && forms.indexOf(input.form) === -1) forms.push(input.form);
  });
  forms.forEach(function (form) {
    form.addEventListener("submit", function (event) {
      var empty = Array.prototype.filter.call(form.querySelectorAll("input[required]"), function (field) {
        return !field.value;
      });
      if (!empty.length) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      empty.forEach(function (field) { field.classList.add("is-invalid"); });
      empty[0].focus();
    }, true);
    form.addEventListener("input", function (event) { event.target.classList.remove("is-invalid"); });
  });
})();
