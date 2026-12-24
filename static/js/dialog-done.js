/* A form in the window has been saved: after adding, the page behind is loaded again where it
   is; after editing, it goes to the result. */
(function () {
  var go = document.currentScript.dataset.go;
  if (go) window.parent.location.assign(go);
  else window.parent.location.reload();
})();
