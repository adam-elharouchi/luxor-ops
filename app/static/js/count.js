// Stock count on the phone: works offline, scans barcodes, reads shelf photos.
(function () {
  var app = document.getElementById("count-app");
  if (!app) return;
  var CSRF = app.dataset.csrf, QUEUE_KEY = "luxor.pendingCounts";
  var form = document.getElementById("count-form");
  var rows = Array.prototype.slice.call(document.querySelectorAll(".count-row"));

  // ---- offline queue ---------------------------------------------------------
  function readQueue() { try { return JSON.parse(localStorage.getItem(QUEUE_KEY) || "[]"); } catch (e) { return []; } }
  function writeQueue(q) { try { localStorage.setItem(QUEUE_KEY, JSON.stringify(q)); } catch (e) {} }

  function showPending() {
    var q = readQueue(), box = document.getElementById("pending");
    var n = q.reduce(function (a, b) { return a + b.counts.length; }, 0);
    if (!n) { box.classList.add("hidden"); return; }
    box.textContent = n + " count" + (n === 1 ? "" : "s") + " saved on this phone, waiting for signal. They'll send by themselves.";
    box.classList.remove("hidden");
  }

  function send(batch) {
    return fetch(app.dataset.syncUrl, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": CSRF },
      body: JSON.stringify(batch)
    }).then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); });
  }

  function flush() {
    var q = readQueue();
    if (!q.length || !navigator.onLine) { showPending(); return Promise.resolve(0); }
    var total = 0;
    return q.reduce(function (p, batch) {
      return p.then(function () {
        return send(batch).then(function (res) {
          total += res.recorded || 0;
          writeQueue(readQueue().filter(function (b) { return b.id !== batch.id; }));
        });
      });
    }, Promise.resolve()).catch(function () {}).then(function () { showPending(); return total; });
  }

  function collect() {
    return rows.map(function (r) {
      var v = r.querySelector("input").value.trim();
      return v === "" ? null : { ingredient_id: r.dataset.id, qty: v };
    }).filter(Boolean);
  }

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var counts = collect();
    if (!counts.length) { alert("Enter at least one count."); return; }
    var batch = { id: Date.now() + "-" + Math.random().toString(36).slice(2), counted_at: new Date().toISOString(), counts: counts };
    var btn = form.querySelector("button");
    btn.disabled = true; btn.textContent = "Saving…";
    var done = function (sent) {
      if (sent) { window.location.href = app.dataset.doneUrl + "?recorded=" + counts.length; return; }
      writeQueue(readQueue().concat([batch]));
      form.reset(); clearPhotoMarks(); showPending();
      btn.disabled = false; btn.textContent = "Submit counts";
      window.scrollTo({ top: 0, behavior: "smooth" });
    };
    if (!navigator.onLine) { done(false); return; }
    send(batch).then(function () { done(true); }, function () { done(false); });
  });

  window.addEventListener("online", flush);
  flush();

  // ---- jump to an item ------------------------------------------------------
  function focusRow(row, note) {
    row.scrollIntoView({ behavior: "smooth", block: "center" });
    row.classList.add("ring-2", "ring-gold", "bg-indigo-50");
    setTimeout(function () { row.classList.remove("ring-2", "ring-gold", "bg-indigo-50"); }, 2500);
    var input = row.querySelector("input");
    setTimeout(function () { input.focus(); }, 350);
  }

  // ---- barcode scanner -------------------------------------------------------
  var sheet = document.getElementById("scan-sheet"), msg = document.getElementById("scan-msg");
  var linkBox = document.getElementById("scan-link"), lastCode = null, hintTimer = null;

  // Same rule as the server (clean_barcode): one spelling per product. A short
  // 8-digit UPC-E (small cans) is written out as its 12-digit UPC-A, and a 13/14-digit
  // EAN/GTIN with extra leading zeros becomes the 12-digit UPC-A too.
  function gtinOk(c) {
    if (!/^\d+$/.test(c) || [8, 12, 13, 14].indexOf(c.length) === -1) return false;
    var t = 0, body = c.slice(0, -1);
    for (var i = 0; i < body.length; i++) t += +body.charAt(body.length - 1 - i) * (i % 2 === 0 ? 3 : 1);
    return (10 - t % 10) % 10 === +c.charAt(c.length - 1);
  }
  function expandUpce(c) {
    if (!/^[01]\d{7}$/.test(c)) return null;
    var ns = c[0], d = c.slice(1, 7), chk = c[7], last = d[5], body;
    if ("012".indexOf(last) !== -1) body = d[0] + d[1] + last + "0000" + d[2] + d[3] + d[4];
    else if (last === "3") body = d.slice(0, 3) + "00000" + d[3] + d[4];
    else if (last === "4") body = d.slice(0, 4) + "00000" + d[4];
    else body = d.slice(0, 5) + "0000" + last;
    var full = ns + body + chk;
    return gtinOk(full) ? full : null;
  }
  function canon(code) {
    code = String(code || "").replace(/[^0-9A-Za-z]/g, "");
    if (/^\d+$/.test(code)) {
      code = expandUpce(code) || code;
      while (code.length > 12 && code.charAt(0) === "0") code = code.slice(1);
    }
    return code;
  }

  // ---- the barcode reader ------------------------------------------------------
  // The phone's own reader where it has one (Android Chrome); everywhere else,
  // iPhones included, zxing-cpp (via the barcode-detector package). It reads short
  // UPC-E codes, small or curved barcodes and full-size photos far better than the
  // JavaScript reader used before.
  var LIB = "https://cdn.jsdelivr.net/npm/barcode-detector@3.2.3/pure/+esm";
  var WANT = ["upc_a", "upc_e", "ean_13", "ean_8", "code_128", "code_39", "qr_code"];
  var detectorP = null, stream = null, video = null, loopTimer = null, busy = false;

  function getDetector() {
    if (detectorP) return detectorP;
    detectorP = Promise.resolve("BarcodeDetector" in window ? window.BarcodeDetector.getSupportedFormats() : [])
      .catch(function () { return []; })
      .then(function (have) {
        if (have.indexOf("upc_a") !== -1 && have.indexOf("upc_e") !== -1) {
          return new window.BarcodeDetector({ formats: WANT.filter(function (f) { return have.indexOf(f) !== -1; }) });
        }
        return import(LIB).then(function (m) { return new m.BarcodeDetector({ formats: WANT }); });
      });
    detectorP.catch(function () { detectorP = null; });       // e.g. offline: try again next time
    return detectorP;
  }

  function startCamera() {
    return navigator.mediaDevices.getUserMedia({ audio: false, video: {
      facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 },
      advanced: [{ focusMode: "continuous" }] } })
      .then(function (s) {
        stream = s;
        video = document.createElement("video");
        video.setAttribute("playsinline", ""); video.muted = true; video.autoplay = true;
        video.className = "w-full h-full object-cover"; video.srcObject = s;
        var box = document.getElementById("scan-video"); box.innerHTML = ""; box.appendChild(video);
        // A little zoom lets you hold the phone further back, where its camera can focus.
        try {
          var track = s.getVideoTracks()[0], caps = track.getCapabilities ? track.getCapabilities() : {};
          if (caps.zoom && caps.zoom.max >= 1.8) track.applyConstraints({ advanced: [{ zoom: 1.8 }] }).catch(function () {});
        } catch (e) {}
        return video.play();
      });
  }

  function scanLoop(det) {
    if (!stream) return;
    if (!busy && video && video.readyState >= 2) {
      busy = true;
      det.detect(video).then(function (found) {
        busy = false;
        if (found.length && stream) handleCode(found[0].rawValue);
      }, function () { busy = false; });
    }
    loopTimer = setTimeout(function () { scanLoop(det); }, 150);
  }

  function stopScanner() {
    clearTimeout(hintTimer); clearTimeout(loopTimer);
    if (stream) { stream.getTracks().forEach(function (t) { t.stop(); }); stream = null; }
    video = null;
    var box = document.getElementById("scan-video");
    box.innerHTML = ""; box.classList.add("hidden");          // no empty black box once the camera is off
  }
  function closeSheet() { stopScanner(); sheet.classList.add("hidden"); }

  function handleCode(code) {
    code = canon(code);
    if (!code) return;
    lastCode = code;
    if (navigator.vibrate) navigator.vibrate(60);
    var row = rows.filter(function (r) { return canon(r.dataset.barcode) === code; })[0];
    if (row) { closeSheet(); focusRow(row); return; }
    stopScanner();
    msg.textContent = "";
    var lead = document.createElement("strong"); lead.textContent = "Read barcode " + code + ". ";
    msg.appendChild(lead);
    msg.appendChild(document.createTextNode(app.dataset.canLink
      ? "It isn't linked to an item yet. Add it below, or pick the item it already is; it's remembered from then on."
      : "It isn't on the count list yet. Add it below and it's remembered from then on."));
    linkBox.classList.remove("hidden");
    document.getElementById("scan-new-name").value = "";
  }

  // A row in the count list for an item added from a scan, in its area's box.
  function addRow(item) {
    var group = document.querySelector('.count-group[data-area="' + item.storage_area.replace(/"/g, '\\"') + '"]');
    if (!group) {
      group = document.createElement("div");
      group.className = "count-group rounded-lg border border-slate-200 bg-white p-4"; group.dataset.area = item.storage_area;
      var h = document.createElement("h2"); h.className = "font-semibold text-sm mb-2"; h.textContent = item.storage_area;
      var list = document.createElement("div"); list.className = "count-rows space-y-1";
      group.appendChild(h); group.appendChild(list);
      form.insertBefore(group, form.querySelector(".count-group") || form.querySelector("button"));
    }
    var row = document.createElement("div");
    row.className = "count-row rounded-md px-1 py-1";
    row.dataset.id = item.id; row.dataset.name = item.name; row.dataset.barcode = item.barcode || "";
    row.innerHTML = '<div class="flex items-center justify-between gap-3"><label class="text-sm flex-1"><span></span> ' +
      '<span class="text-xs text-slate-400"></span> <span class="text-[11px] text-green-700">new</span></label>' +
      '<input type="number" step="0.1" min="0" inputmode="decimal" class="w-28 rounded-md border border-slate-300 px-2 py-2 text-right text-base"></div>' +
      '<div class="photo-note hidden text-[11px] text-indigo-700 text-right mt-0.5"></div>';
    var spans = row.querySelectorAll("label span");
    spans[0].textContent = item.name; spans[1].textContent = item.unit;
    var input = row.querySelector("input"); input.id = "count_" + item.id; input.name = "count_" + item.id;
    row.querySelector("label").htmlFor = input.id;
    group.querySelector(".count-rows").insertBefore(row, group.querySelector(".count-rows").firstChild);
    rows.push(row);
    return row;
  }

  document.getElementById("scan-new").addEventListener("submit", function (e) {
    e.preventDefault();
    var btn = this.querySelector("button"), name = document.getElementById("scan-new-name").value.trim();
    if (!name) return;
    if (!navigator.onLine) { msg.textContent = "Adding an item needs signal. Count it later, or find it in the list."; return; }
    btn.disabled = true;
    fetch(app.dataset.newItemUrl, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": CSRF },
      body: JSON.stringify({ name: name, unit: document.getElementById("scan-new-unit").value,
                             storage_area: document.getElementById("scan-new-area").value, barcode: lastCode })
    }).then(function (r) { return r.json().then(function (d) { if (!r.ok) throw new Error(d.error || ""); return d; }); })
      .then(function (item) {
        var row = rows.filter(function (r) { return r.dataset.id === item.id; })[0];
        if (row) row.dataset.barcode = item.barcode; else row = addRow(item);
        closeSheet(); focusRow(row);
      }).catch(function (err) { msg.textContent = err.message || "Couldn't add it (no signal?). Try again."; })
      .then(function () { btn.disabled = false; });
  });

  document.getElementById("scan-btn").addEventListener("click", function () {
    sheet.classList.remove("hidden"); linkBox.classList.add("hidden");
    document.getElementById("scan-video").classList.remove("hidden");
    msg.textContent = "Starting the camera…";
    getDetector().catch(function () {
      throw new Error("The scanner needs signal the first time it's used. Type the number under the bars instead.");
    }).then(function (det) {
      return startCamera().then(function () { return det; }, function () {
        throw new Error("The camera couldn't start (allow camera access for Luxor Ops). Take a photo of the barcode instead, or type the number below.");
      });
    }).then(function (det) {
      msg.textContent = "Hold the barcode flat and steady, about a hand's width away. On a can, turn it so the bars face you.";
      hintTimer = setTimeout(function () {
        if (stream) msg.textContent = "Not reading? Tap “Take a photo of the barcode instead” below, or type the number under the bars.";
      }, 8000);
      scanLoop(det);
    }).catch(function (e) {
      stopScanner();
      msg.textContent = e.message;
    });
  });

  // Backup: a still photo is far sharper than the live video. Read it on the phone
  // first; if the bars still can't be read, the server reads the printed digits.
  // Free the camera before the phone's own camera opens for the photo.
  document.getElementById("scan-photo").addEventListener("click", function () { stopScanner(); });
  document.getElementById("scan-photo-input").addEventListener("change", function () {
    var file = this.files && this.files[0]; this.value = "";
    if (!file) return;
    stopScanner(); linkBox.classList.add("hidden");
    msg.textContent = "Reading the barcode in your photo…";
    getDetector().then(function (det) {
      return createImageBitmap(file).then(function (bmp) { return det.detect(bmp); });
    }).then(function (found) {
      if (!found.length) throw new Error("none");
      return found[0].rawValue;
    }).catch(function () {
      if (!navigator.onLine) throw new Error("Couldn't read the bars, and reading the digits needs signal. Type the number under the bars instead.");
      msg.textContent = "Reading the numbers under the barcode…";
      return shrink(file).then(function (blob) {
        var fd = new FormData(); fd.append("photo", blob, "barcode.jpg");
        return fetch(app.dataset.barcodePhotoUrl, { method: "POST", credentials: "same-origin", headers: { "X-CSRFToken": CSRF }, body: fd });
      }).then(function (r) { return r.json().then(function (d) { if (!r.ok) throw new Error(d.error || ""); return d.code; }); });
    }).then(handleCode, function (e) {
      msg.textContent = (e && e.message) || "Couldn't read the barcode in that photo. Get closer, avoid glare, or type the number under the bars.";
    });
  });

  document.getElementById("scan-close").addEventListener("click", closeSheet);
  sheet.addEventListener("click", function (e) { if (e.target === sheet) closeSheet(); });
  document.getElementById("scan-manual").addEventListener("submit", function (e) {
    e.preventDefault(); handleCode(document.getElementById("scan-manual-code").value);
  });
  var linkSave = document.getElementById("scan-link-save");
  if (linkSave) linkSave.addEventListener("click", function () {
    var id = document.getElementById("scan-link-select").value, btn = this;
    btn.disabled = true;
    fetch(app.dataset.linkUrl, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": CSRF },
      body: JSON.stringify({ ingredient_id: id, barcode: lastCode })
    }).then(function (r) {
      if (!r.ok) throw new Error();
      rows.forEach(function (r) { if (canon(r.dataset.barcode) === lastCode) r.dataset.barcode = ""; });
      var row = rows.filter(function (r) { return r.dataset.id === id; })[0];
      row.dataset.barcode = lastCode; closeSheet(); focusRow(row);
    }).catch(function () { msg.textContent = "Couldn't save the link (no signal?). Try again."; })
      .then(function () { btn.disabled = false; });
  });

  // ---- count from a photo ----------------------------------------------------
  var photoStatus = document.getElementById("photo-status");
  function clearPhotoMarks() {
    rows.forEach(function (r) { var n = r.querySelector(".photo-note"); n.classList.add("hidden"); n.textContent = ""; });
  }
  function shrink(file) {
    // Phone photos are large; send a smaller JPEG (faster, and plenty to read a shelf).
    return new Promise(function (ok) {
      var img = new Image(), url = URL.createObjectURL(file);
      img.onload = function () {
        var max = 1600, s = Math.min(1, max / Math.max(img.width, img.height));
        var c = document.createElement("canvas"); c.width = Math.round(img.width * s); c.height = Math.round(img.height * s);
        c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
        URL.revokeObjectURL(url);
        c.toBlob(function (b) { ok(b || file); }, "image/jpeg", 0.82);
      };
      img.onerror = function () { ok(file); };
      img.src = url;
    });
  }
  // Things the photo showed that aren't on the stock list: counted anyway, one tap to add.
  var unlistedBox = document.getElementById("photo-unlisted");
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function showUnlisted(list) {
    unlistedBox.innerHTML = "";
    if (!list.length) { unlistedBox.classList.add("hidden"); return; }
    unlistedBox.appendChild(el("div", "text-sm font-medium text-slate-900", "In the photo, not on your list"));
    unlistedBox.appendChild(el("p", "text-xs text-slate-500", "Check the name and count, then add it. It goes on the stock list and into this count."));
    list.forEach(function (u) {
      var card = el("div", "unlisted rounded-md border border-slate-200 p-2.5 space-y-2");
      var name = el("input", "w-full rounded-md border border-slate-300 px-2 py-2 text-base");
      name.maxLength = 80; name.value = u.name; name.setAttribute("aria-label", "Name");
      var grid = el("div", "grid grid-cols-3 gap-2");
      var qty = el("input", "min-w-0 rounded-md border border-slate-300 px-2 py-2 text-base text-right");
      qty.type = "number"; qty.step = "0.1"; qty.min = "0"; qty.inputMode = "decimal"; qty.placeholder = "How many";
      qty.setAttribute("aria-label", "Count"); if (u.qty != null) qty.value = u.qty;
      var unit = el("select", "min-w-0 rounded-md border border-slate-300 px-2 py-2 bg-white text-base text-slate-900");
      unit.setAttribute("aria-label", "Counted in");
      ["each", "oz", "g"].forEach(function (v) { var o = el("option", null, v); o.value = v; if (v === u.unit) o.selected = true; unit.appendChild(o); });
      var area = el("input", "min-w-0 rounded-md border border-slate-300 px-2 py-2 text-base text-slate-900");
      area.maxLength = 60; area.placeholder = "Kept in"; area.setAttribute("list", "scan-areas"); area.setAttribute("aria-label", "Kept in");
      grid.appendChild(qty); grid.appendChild(unit); grid.appendChild(area);
      var row2 = el("div", "flex items-center gap-3");
      var note = el("span", "flex-1 text-[11px] text-slate-500", u.note || "");
      var add = el("button", "btn-gold px-4 py-2 text-sm", "Add");
      add.type = "button";
      row2.appendChild(note); row2.appendChild(add);
      card.appendChild(name); card.appendChild(grid); card.appendChild(row2);
      unlistedBox.appendChild(card);
      add.addEventListener("click", function () {
        var n = name.value.trim();
        if (!n) { name.focus(); return; }
        if (!navigator.onLine) { note.textContent = "Adding an item needs signal. Try again when you have it."; return; }
        add.disabled = true; add.textContent = "Adding…";
        fetch(app.dataset.newItemUrl, {
          method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json", "X-CSRFToken": CSRF },
          body: JSON.stringify({ name: n, unit: unit.value, storage_area: area.value })
        }).then(function (r) { return r.json().then(function (d) { if (!r.ok) throw new Error(d.error || ""); return d; }); })
          .then(function (item) {
            var row = rows.filter(function (r) { return r.dataset.id === item.id; })[0] || addRow(item);
            if (qty.value !== "") row.querySelector("input").value = qty.value;
            var pn = row.querySelector(".photo-note");
            pn.textContent = item.existed ? "Already on the list; count from the photo. Check it." : "Added from the photo. Check the count.";
            pn.classList.remove("hidden");
            card.remove();
            if (!unlistedBox.querySelector(".unlisted")) unlistedBox.classList.add("hidden");
            row.scrollIntoView({ behavior: "smooth", block: "center" });
          }).catch(function (err) {
            note.textContent = err.message || "Couldn't add it (no signal?). Try again.";
            add.disabled = false; add.textContent = "Add";
          });
      });
    });
    unlistedBox.classList.remove("hidden");
  }

  document.getElementById("photo-input").addEventListener("change", function () {
    var file = this.files && this.files[0]; this.value = "";
    if (!file) return;
    if (!navigator.onLine) { photoStatus.textContent = "Reading photos needs signal. Count by hand for now; it'll still save offline."; photoStatus.classList.remove("hidden"); return; }
    photoStatus.textContent = "Reading the photo… (a few seconds)"; photoStatus.classList.remove("hidden");
    shrink(file).then(function (blob) {
      var fd = new FormData(); fd.append("photo", blob, "shelf.jpg");
      return fetch(app.dataset.photoUrl, { method: "POST", credentials: "same-origin", headers: { "X-CSRFToken": CSRF }, body: fd });
    }).then(function (r) { return r.json().then(function (d) { if (!r.ok) throw new Error(d.error || "error"); return d; }); })
      .then(function (d) {
        clearPhotoMarks();
        d.items.forEach(function (it) {
          var row = rows.filter(function (r) { return r.dataset.id === it.ingredient_id; })[0];
          if (!row) return;
          row.querySelector("input").value = it.qty;
          var n = row.querySelector(".photo-note");
          n.textContent = "From photo (" + it.confidence + " confidence)" + (it.note ? ": " + it.note : "") + ". Check it.";
          n.classList.remove("hidden");
        });
        var unl = (d.unrecognised || []).filter(function (u) { return u && u.name; });
        var text = d.items.length
          ? "Filled in " + d.items.length + " item" + (d.items.length === 1 ? "" : "s") + " from the photo. Check each number, fix anything that's off, then Submit."
          : unl.length ? "Nothing from your list in that photo."
          : "Couldn't recognise anything in that photo. Try closer, with labels facing the camera.";
        if (unl.length) text += " It also counted " + unl.length + " thing" + (unl.length === 1 ? "" : "s") + " that " + (unl.length === 1 ? "isn't" : "aren't") + " on your list yet; add " + (unl.length === 1 ? "it" : "them") + " below.";
        photoStatus.textContent = text;
        showUnlisted(unl);
        if (d.items.length) {
          var first = rows.filter(function (r) { return r.dataset.id === d.items[0].ingredient_id; })[0];
          if (first) first.scrollIntoView({ behavior: "smooth", block: "center" });
        }
      }).catch(function (e) { photoStatus.textContent = e.message && e.message !== "error" ? e.message : "Couldn't read that photo. Try again, or count by hand."; });
  });
})();
