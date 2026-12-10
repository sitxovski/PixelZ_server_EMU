// Pixelz admin — tiny progressive enhancements (everything also works without JS except the rewards editor).
(function () {
  "use strict";

  // ---- confirmation for dangerous forms
  document.addEventListener("submit", function (e) {
    var f = e.target;
    var msg = f.getAttribute && f.getAttribute("data-confirm");
    if (msg && !window.confirm(msg)) { e.preventDefault(); return; }
    // serialize rewards editors right before submit
    f.querySelectorAll(".rewards-editor").forEach(serializeRewards);
  }, true);

  // ---- item catalog (datalist + labels)
  var items = null, itemsWaiters = [];
  function loadItems(cb) {
    if (items) { cb(items); return; }
    itemsWaiters.push(cb);
    if (itemsWaiters.length > 1) return;
    fetch("/admin/items.json", { credentials: "same-origin" }).then(function (r) { return r.json(); }).then(function (d) {
      items = {};
      var dl = document.createElement("datalist");
      dl.id = "gde-items";
      d.forEach(function (it) {
        items[it.key] = it;
        var o = document.createElement("option");
        o.value = it.key;
        o.label = it.label;
        o.textContent = it.label;
        dl.appendChild(o);
      });
      document.body.appendChild(dl);
      itemsWaiters.forEach(function (w) { w(items); });
    }).catch(function () { items = {}; itemsWaiters.forEach(function (w) { w(items); }); });
  }
  window.pixelzItems = loadItems;

  function labelFor(key) {
    var it = items && items[key];
    return it ? it.label : (key ? "(unknown key)" : "");
  }

  // ---- rewards editor
  function addRow(ed, name, count) {
    var row = document.createElement("div");
    row.className = "rw-row";
    row.innerHTML = '<input class="rw-name" list="gde-items" placeholder="item key (other2…)">' +
      '<input class="rw-count" type="number" min="1" placeholder="count">' +
      '<span class="rw-label"></span> <button type="button" class="btn small danger rw-del">×</button>';
    var n = row.querySelector(".rw-name"), c = row.querySelector(".rw-count"), l = row.querySelector(".rw-label");
    n.value = name || "";
    c.value = (count === undefined || count === null) ? 1 : count;
    function upd() { l.textContent = labelFor(n.value.trim()); serializeRewards(ed); }
    n.addEventListener("input", upd);
    c.addEventListener("input", upd);
    row.querySelector(".rw-del").addEventListener("click", function () { row.remove(); serializeRewards(ed); });
    ed.querySelector(".rw-rows").appendChild(row);
    loadItems(function () { l.textContent = labelFor(n.value.trim()); });
    return row;
  }
  function serializeRewards(ed) {
    var out = [];
    ed.querySelectorAll(".rw-row").forEach(function (r) {
      var n = r.querySelector(".rw-name").value.trim(), c = r.querySelector(".rw-count").value.trim();
      if (n) out.push({ name: n, count: parseInt(c || "1", 10) || 1 });
    });
    ed.querySelector('input[type=hidden]').value = JSON.stringify(out);
  }
  function initRewards(ed) {
    var hidden = ed.querySelector('input[type=hidden]');
    var cur = [];
    try { cur = JSON.parse(hidden.value || "[]") || []; } catch (e) { cur = []; }
    cur.forEach(function (r) { addRow(ed, r.name, r.count); });
    ed.querySelector(".rw-add").addEventListener("click", function () {
      addRow(ed, "", 1).querySelector(".rw-name").focus();
    });
    loadItems(function () {});
  }

  // ---- JSON helpers
  function initJsonTools(btn) {
    btn.addEventListener("click", function () {
      var ta = document.getElementById(btn.getAttribute("data-json-format"));
      var out = document.getElementById(btn.getAttribute("data-json-format") + "-status");
      try {
        var v = ta.value.trim() === "" ? null : JSON.parse(ta.value);
        if (v !== null) ta.value = JSON.stringify(v, null, 2);
        if (out) { out.textContent = "valid JSON"; out.className = "okline small"; }
      } catch (e) {
        if (out) { out.textContent = "invalid JSON: " + e.message; out.className = "cat-error small"; }
      }
    });
  }
  function initSample(btn) {
    btn.addEventListener("click", function () {
      var ta = document.getElementById(btn.getAttribute("data-target"));
      var src = document.getElementById(btn.getAttribute("data-sample"));
      if (ta.value.trim() && ta.value.trim() !== "{}" && !window.confirm("Replace the current payload with the sample?")) return;
      ta.value = JSON.stringify(JSON.parse(src.textContent), null, 2);
    });
  }

  // ---- datetime helpers: data-shift="<input name>|<seconds>" and data-now="<input name>"
  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function fmtUtc(d) {
    return d.getUTCFullYear() + "-" + pad(d.getUTCMonth() + 1) + "-" + pad(d.getUTCDate()) + "T" +
      pad(d.getUTCHours()) + ":" + pad(d.getUTCMinutes()) + ":" + pad(d.getUTCSeconds());
  }
  function parseUtc(s) {
    var m = /^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)(?::(\d\d))?$/.exec(s || "");
    return m ? new Date(Date.UTC(+m[1], m[2] - 1, +m[3], +m[4], +m[5], +(m[6] || 0))) : null;
  }
  function initDtButtons(btn) {
    btn.addEventListener("click", function () {
      var form = btn.closest("form");
      var spec = btn.getAttribute("data-now") || btn.getAttribute("data-shift");
      var parts = spec.split("|");
      var inp = form.querySelector('[name="' + parts[0] + '"]');
      if (!inp) return;
      var base;
      if (btn.hasAttribute("data-now")) {
        base = new Date((+document.body.getAttribute("data-game-now") || Date.now() / 1000) * 1000);
      } else {
        base = parseUtc(inp.value) || new Date();
        base = new Date(base.getTime() + (+parts[1]) * 1000);
      }
      inp.value = fmtUtc(base);
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll(".rewards-editor").forEach(initRewards);
    document.querySelectorAll("[data-json-format]").forEach(initJsonTools);
    document.querySelectorAll("[data-sample]").forEach(initSample);
    document.querySelectorAll("[data-now],[data-shift]").forEach(initDtButtons);
    document.querySelectorAll("[data-autosubmit]").forEach(function (el) {
      el.addEventListener("change", function () { el.form.submit(); });
    });
    document.querySelectorAll("[data-check-all]").forEach(function (cb) {
      cb.addEventListener("change", function () {
        document.querySelectorAll('input[type=checkbox][name="' + cb.getAttribute("data-check-all") + '"]')
          .forEach(function (x) { x.checked = cb.checked; });
      });
    });
  });
})();
