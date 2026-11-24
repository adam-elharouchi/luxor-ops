/* Availability paint grid: tap/drag to paint 30-minute slots. Vanilla JS, the
   only custom client-side code in the app. State is serialized into a hidden
   field; the server compresses contiguous same-state slots into blocks. */
(function () {
  var grid = document.getElementById("avail-grid");
  if (!grid) return;
  var hidden = document.getElementById("grid_json");
  var COLORS = { available: "#6E5634", preferred: "#BC8D53" };  // brand gold, dim and full (dark theme)
  var brush = "available";
  var painting = false;

  function setBrush(b, btn) {
    brush = b;
    document.querySelectorAll("[data-brush]").forEach(function (el) {
      el.classList.remove("ring-2", "ring-offset-1", "ring-slate-800");
    });
    if (btn) btn.classList.add("ring-2", "ring-offset-1", "ring-slate-800");
  }

  document.querySelectorAll("[data-brush]").forEach(function (btn) {
    btn.addEventListener("click", function () { setBrush(btn.getAttribute("data-brush"), btn); });
  });

  function apply(cell) {
    if (!cell || !cell.hasAttribute("data-slot")) return;
    if (brush === "clear") {
      delete cell.dataset.pref;
      cell.style.backgroundColor = "";
    } else {
      cell.dataset.pref = brush;
      cell.style.backgroundColor = COLORS[brush];
    }
  }

  function serialize() {
    var state = {};
    grid.querySelectorAll("[data-slot]").forEach(function (cell) {
      var p = cell.dataset.pref;
      if (p) {
        var d = cell.dataset.day;
        if (!state[d]) state[d] = {};
        state[d][cell.dataset.slot] = p;
      }
    });
    if (hidden) hidden.value = JSON.stringify(state);
  }

  // Paint color for server-prefilled cells.
  grid.querySelectorAll("[data-slot]").forEach(function (cell) {
    if (cell.dataset.pref) cell.style.backgroundColor = COLORS[cell.dataset.pref] || "";
  });

  grid.addEventListener("pointerdown", function (e) {
    var cell = e.target.closest("[data-slot]");
    if (!cell) return;
    e.preventDefault();
    painting = true;
    apply(cell);
  });

  // Works for both mouse and touch drag (touch keeps the original target, so we
  // hit-test the point under the finger).
  grid.addEventListener("pointermove", function (e) {
    if (!painting) return;
    var el = document.elementFromPoint(e.clientX, e.clientY);
    if (el) apply(el.closest ? el.closest("[data-slot]") : el);
  });

  document.addEventListener("pointerup", function () {
    if (painting) { painting = false; serialize(); }
  });

  var form = grid.closest("form");
  if (form) form.addEventListener("submit", serialize);

  setBrush("available", document.querySelector('[data-brush="available"]'));
  serialize();
})();
