/* A thin scrollbar over the content: it takes no width and fades in when there is something
   to scroll. Without this script the ordinary (also thin) scrollbar stays. */
(function () {
  "use strict";
  var AREAS = ".settings-content, .table-surface.scroll-y, .day-list";

  function attach(el) {
    if (el.seBar && el.seBar.isConnected) return;
    var host = el.parentElement;
    if (getComputedStyle(host).position === "static") host.style.position = "relative";
    var bar = document.createElement("div");
    var thumb = document.createElement("i");
    bar.className = "sbar";
    bar.setAttribute("aria-hidden", "true");
    bar.appendChild(thumb);
    host.appendChild(bar);
    el.seBar = bar;
    el.classList.add("nsb");

    function sizes() {
      var track = el.offsetHeight - 4;
      var height = Math.max(28, (el.clientHeight / el.scrollHeight) * track);
      return { track: track, height: height, range: el.scrollHeight - el.clientHeight };
    }
    function sync() {
      var s = sizes();
      bar.classList.toggle("on", s.range > 1);
      if (s.range <= 1) return;
      bar.style.left = (el.offsetLeft + el.offsetWidth - 6) + "px";
      bar.style.top = (el.offsetTop + 2) + "px";
      bar.style.height = s.track + "px";
      thumb.style.height = s.height + "px";
      thumb.style.transform = "translateY(" + (el.scrollTop / s.range) * (s.track - s.height) + "px)";
    }
    function drag(event) {
      var s = sizes();
      var y = event.clientY - bar.getBoundingClientRect().top - s.height / 2;
      el.scrollTop = (y / (s.track - s.height)) * s.range;
    }
    bar.addEventListener("pointerdown", function (event) {
      if (event.button) return;
      event.preventDefault();
      bar.setPointerCapture(event.pointerId);
      bar.classList.add("drag");
      drag(event);
    });
    bar.addEventListener("pointermove", function (event) {
      if (bar.classList.contains("drag")) drag(event);
    });
    bar.addEventListener("lostpointercapture", function () { bar.classList.remove("drag"); });
    el.addEventListener("scroll", sync, { passive: true });
    var observer = new ResizeObserver(sync);
    observer.observe(el);
    Array.prototype.forEach.call(el.children, function (child) { observer.observe(child); });
    sync();
  }

  function scan() { document.querySelectorAll(AREAS).forEach(attach); }
  new MutationObserver(scan).observe(document.body, { childList: true, subtree: true });
  scan();
})();
