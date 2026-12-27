/* A thin scrollbar over the content: it takes no width and fades in when there is something
   to scroll. Without this script the ordinary (also thin) scrollbar stays. */
(function () {
  "use strict";
  var AREAS = ".settings-content, .table-surface.scroll-y, .day-list, textarea";
  var OVER = 3;  // how far the track runs past each edge

  function attach(el) {
    if (el.seBar && el.seBar.isConnected) { el.seSync(); return; }
    var page = el === document.scrollingElement;  // the page itself (also the form inside a window)
    var host = page ? document.body : el.parentElement;
    if (getComputedStyle(host).position === "static") host.style.position = "relative";
    var bar = document.createElement("div");
    var thumb = document.createElement("i");
    bar.className = "sbar";
    bar.setAttribute("aria-hidden", "true");
    bar.appendChild(thumb);
    var clip = document.createElement("div");
    clip.className = "sbclip";
    clip.appendChild(bar);
    host.appendChild(clip);
    el.seBar = bar;
    el.classList.add("nsb");

    function sizes() {
      // nothing of a header shows through: the track starts under it
      var header = page ? document.querySelector(".app-navbar") : el.querySelector(":scope > table > thead");
      var cut = !header ? 0 : page ? Math.max(0, header.getBoundingClientRect().bottom) : header.offsetHeight;
      var view = (page ? el.clientHeight : el.offsetHeight) - cut;
      var track = view + 2 * OVER;
      var height = Math.max(28, (el.clientHeight / el.scrollHeight) * track);
      return { cut: cut, view: view, track: track, height: height, range: el.scrollHeight - el.clientHeight };
    }
    function sync() {
      var s = sizes();
      bar.classList.toggle("on", s.range > 1);
      // without a scrollbar there is nothing to scroll, not even by a rounding pixel
      if (!page) {
        el.style.overflowY = s.range > 1 ? "" : "hidden";
        if (s.range <= 1) el.scrollTop = 0;
      }
      if (s.range <= 1) return;
      if (page) { clip.style.position = "fixed"; clip.style.zIndex = "1040"; }
      // inside the border of the area, right beside it
      clip.style.left = (page ? 0 : el.offsetLeft + el.clientLeft) + "px";
      clip.style.top = (page ? s.cut : el.offsetTop + el.clientTop + s.cut) + "px";
      clip.style.width = el.clientWidth + "px";
      clip.style.height = (page ? s.view : s.view - 2 * el.clientTop) + "px";
      if (!page) {
        // the corners of the inner side of the border; under a header the top is straight
        var inner = Math.max(0, parseFloat(getComputedStyle(el).borderBottomRightRadius) - el.clientTop) + "px";
        var upper = s.cut ? "0" : inner;
        clip.style.borderRadius = upper + " " + upper + " " + inner + " " + inner;
      }
      bar.style.top = -OVER + "px";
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
    (page ? window : el).addEventListener("scroll", sync, { passive: true });
    if (page) window.addEventListener("resize", sync);
    el.addEventListener("input", sync);
    el.seSync = sync;
    var observer = new ResizeObserver(sync);
    if (page) observer.observe(document.body);
    observer.observe(el);
    Array.prototype.forEach.call((page ? document.body : el).children, function (child) { observer.observe(child); });
    sync();
  }

  function scan() {
    document.querySelectorAll(AREAS).forEach(attach);
    var kind = document.body.classList;  // the settings window scrolls inside, not as a page
    if (!kind.contains("is-embedded") || kind.contains("is-form")) attach(document.scrollingElement);
  }
  new MutationObserver(scan).observe(document.body, { childList: true, subtree: true });
  scan();
})();
