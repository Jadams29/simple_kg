// src/simple_kg/viewer/assets/viewer.js
// The serve page: tick documents in the register, draw them and their neighbours, export.
// Text from the database is always inserted with textContent.
(function () {
  "use strict";

  var PAGE = 100;
  var root = document.getElementById("viewer");
  var ticked = new Map();          // id -> {id, title, status}
  var listState = { q: "", status: "", label: "", offset: 0, total: 0 };
  var draw = { hops: 1, direction: "both", labels: null, mode: "2d" };
  var allLabels = [];
  var view = null;                 // the mounted graph (SimpleKG.mount result)
  var filters = {};                // show/hide state carried across redraws
  var drawSeq = 0;
  var listSeq = 0;
  var drawTimer = 0;

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (key) {
      var value = attrs[key];
      if (key === "text") node.textContent = value;
      else if (key === "class") node.className = value;
      else if (key.indexOf("on") === 0) node.addEventListener(key.slice(2), value);
      else if (value === true) node.setAttribute(key, "");
      else if (value !== false && value != null) node.setAttribute(key, value);
    });
    (children || []).forEach(function (child) {
      if (child) node.appendChild(typeof child === "string" ? document.createTextNode(child) : child);
    });
    return node;
  }

  function getJson(url) {
    return fetch(url, { headers: { Accept: "application/json" } }).then(function (r) {
      return r.json().then(function (body) {
        if (!r.ok) throw new Error(body.error || ("request failed (" + r.status + ")"));
        return body;
      });
    });
  }

  function query(params) {
    var parts = [];
    Object.keys(params).forEach(function (key) {
      var value = params[key];
      (Array.isArray(value) ? value : [value]).forEach(function (v) {
        if (v !== null && v !== undefined && v !== "") parts.push(encodeURIComponent(key) + "=" + encodeURIComponent(v));
      });
    });
    return parts.join("&");
  }

  function plural(n, word) { return n.toLocaleString() + " " + word + (n === 1 ? "" : "s"); }

  // -- layout -------------------------------------------------------------------------------
  var dbLine = el("p", { text: "Loading…" });
  var search = el("input", { type: "search", placeholder: "Search ID or title", "aria-label": "Search documents" });
  var statusSel = el("select", { "aria-label": "Filter by status" }, [
    el("option", { value: "", text: "All documents" }),
    el("option", { value: "ingested", text: "Processed" }),
    el("option", { value: "referenced", text: "Referenced only" })
  ]);
  var labelSel = el("select", { "aria-label": "Filter by label" }, [el("option", { value: "", text: "All labels" })]);
  var list = el("ul", { class: "kv-list", "aria-label": "Documents" });
  var listNote = el("p", { class: "kv-note", hidden: true });
  var moreBtn = el("button", { type: "button", onclick: function () { loadList(false); } });
  var more = el("div", { class: "kv-more", hidden: true }, [moreBtn]);

  var tickedLine = el("strong", { text: "Nothing ticked" });
  var clearBtn = el("button", { type: "button", class: "kv-link", text: "Clear", hidden: true, onclick: clearTicks });

  function segmented(name, label, items, current, onPick) {
    return el("fieldset", { class: "kv-opt" }, [
      el("legend", { text: label }),
      el("div", { class: "kv-seg" }, items.map(function (item) {
        var input = el("input", { type: "radio", name: name, value: item[0], checked: item[0] === current,
          onchange: function () { onPick(item[0]); } });
        return el("label", { title: item[2] || null }, [input, el("span", { text: item[1] })]);
      }))
    ]);
  }
  var labelBoxes = el("div", { class: "kv-labels" });
  var exportBtn = el("button", { type: "button", class: "kv-export", disabled: true, onclick: exportHtml, text: "Export HTML (2D)" });

  var register = el("aside", { class: "kv-register" }, [
    el("header", { class: "kv-head" }, [el("h1", { text: "Reference graph" }), dbLine]),
    el("div", { class: "kv-search" }, [search, el("div", { class: "kv-filters" }, [statusSel, labelSel])]),
    el("div", { class: "kv-colhead", "aria-hidden": "true" }, [
      el("span"), el("span"), el("span", { text: "Document" }), el("span", { text: "Out" }), el("span", { text: "In" })
    ]),
    list, listNote, more,
    el("section", { class: "kv-draw", "aria-label": "Drawing options" }, [
      el("div", { class: "kv-ticked" }, [tickedLine, clearBtn]),
      segmented("hops", "Steps out", [["0", "0"], ["1", "1"], ["2", "2"], ["3", "3"]], "1",
        function (v) { draw.hops = Number(v); scheduleDraw(); }),
      segmented("direction", "Follow", [["both", "Both"], ["out", "Made", "References this document makes"],
        ["in", "Received", "References made to this document"]], "both",
        function (v) { draw.direction = v; scheduleDraw(); }),
      el("div", { class: "kv-opt" }, [el("span", { text: "Labels" }), labelBoxes]),
      segmented("mode", "View", [["2d", "2D"], ["3d", "3D"]], "2d",
        function (v) { draw.mode = v; exportBtn.textContent = "Export HTML (" + v.toUpperCase() + ")"; scheduleDraw(0); }),
      exportBtn
    ])
  ]);

  var graphBox = el("div", { class: "kv-graph" });
  var emptyText = el("p", { text: "Tick documents in the list to draw them and the documents they connect to." });
  var empty = el("div", { class: "kv-empty" }, [emptyText]);
  var busy = el("div", { class: "kv-busy", hidden: true, role: "status", text: "Drawing…" });
  var sheet = el("main", { class: "kv-sheet" }, [graphBox, empty, busy]);
  root.appendChild(el("div", { class: "kv" }, [register, sheet]));

  // -- document register ----------------------------------------------------------------------
  function docRow(doc) {
    var box = el("input", { type: "checkbox", checked: ticked.has(doc.id), "aria-label": "Draw " + doc.id });
    var row = el("li", { class: "kv-doc" + (ticked.has(doc.id) ? " is-ticked" : "") }, [
      box,
      el("span", { class: "skg-glyph " + (doc.status === "ingested" ? "is-processed" : "is-referenced"),
        title: doc.status === "ingested" ? "Processed" : "Referenced only" }),
      el("span", {}, [
        el("span", { class: "kv-id", text: doc.id }),
        el("span", { class: "kv-title" + (doc.title ? "" : " is-empty"), text: doc.title || "No title" })
      ]),
      el("span", { class: "kv-num", text: String(doc.out) }),
      el("span", { class: "kv-num", text: String(doc["in"]) })
    ]);
    function toggle(on) {
      if (on) ticked.set(doc.id, doc); else ticked.delete(doc.id);
      box.checked = on;
      row.classList.toggle("is-ticked", on);
      tickedChanged();
    }
    box.addEventListener("change", function () { toggle(box.checked); });
    row.addEventListener("click", function (e) { if (e.target !== box) toggle(!box.checked); });
    return row;
  }

  function loadList(reset) {
    if (reset) listState.offset = 0;
    var seq = ++listSeq;
    var url = "/api/documents?" + query({ q: listState.q, status: listState.status, label: listState.label,
      offset: listState.offset, limit: PAGE });
    return getJson(url).then(function (page) {
      if (seq !== listSeq) return;
      if (reset) list.textContent = "";
      page.items.forEach(function (doc) { list.appendChild(docRow(doc)); });
      listState.total = page.total;
      listState.offset += page.items.length;
      var left = page.total - listState.offset;
      more.hidden = left <= 0;
      moreBtn.textContent = left > PAGE
        ? "Show " + PAGE + " more (" + left.toLocaleString() + " not shown)"
        : "Show the last " + plural(left, "document");
      listNote.hidden = page.total > 0;
      listNote.textContent = listState.q
        ? "No documents match “" + listState.q + "”."
        : "No documents match these filters.";
    }).catch(function (err) {
      listNote.hidden = false;
      listNote.textContent = "Could not load the list: " + err.message;
    });
  }

  var searchTimer = 0;
  search.addEventListener("input", function () {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(function () { listState.q = search.value.trim(); loadList(true); }, 200);
  });
  statusSel.addEventListener("change", function () { listState.status = statusSel.value; loadList(true); });
  labelSel.addEventListener("change", function () { listState.label = labelSel.value; loadList(true); });

  function clearTicks() {
    ticked.clear();
    Array.prototype.forEach.call(list.querySelectorAll(".kv-doc"), function (row) {
      row.classList.remove("is-ticked");
      row.querySelector("input").checked = false;
    });
    tickedChanged();
  }

  function tickedChanged() {
    var n = ticked.size;
    tickedLine.textContent = n ? plural(n, "document") + " ticked" : "Nothing ticked";
    clearBtn.hidden = n === 0;
    scheduleDraw();
  }

  // -- drawing ------------------------------------------------------------------------------
  function selection() {
    return { start: Array.from(ticked.keys()), hops: draw.hops, direction: draw.direction, label: draw.labels };
  }

  function saveHash() {
    var params = selection();
    params.mode = draw.mode;
    history.replaceState(null, "", ticked.size ? "#" + query(params) : location.pathname);
  }

  function scheduleDraw(delay) {
    clearTimeout(drawTimer);
    drawTimer = setTimeout(redraw, delay === undefined ? 250 : delay);
  }

  function showEmpty(text, isError) {
    if (view) { filters = view.state(); view.destroy(); view = null; }
    emptyText.textContent = text;
    emptyText.className = isError ? "is-error" : "";
    empty.hidden = false;
    exportBtn.disabled = true;
  }

  function redraw() {
    saveHash();
    if (!ticked.size) {
      showEmpty("Tick documents in the list to draw them and the documents they connect to.");
      return;
    }
    if (draw.labels && !draw.labels.length) {
      showEmpty("Tick at least one label to follow.");
      return;
    }
    var seq = ++drawSeq;
    busy.hidden = false;
    getJson("/api/graph?" + query(selection())).then(function (data) {
      if (seq !== drawSeq) return;
      if (view) { filters = view.state(); view.destroy(); }
      empty.hidden = true;
      view = window.SimpleKG.mount(graphBox, data, { mode: draw.mode, initial: filters, findPlaceholder: "Find in this graph" });
      exportBtn.disabled = false;
    }).catch(function (err) {
      if (seq === drawSeq) showEmpty("Could not draw the graph: " + err.message, true);
    }).then(function () {
      if (seq === drawSeq) busy.hidden = true;
    });
  }

  function exportHtml() {
    if (!view) return;
    var state = view.state();
    var params = selection();
    params.mode = draw.mode;
    params.hide_status = state.hideStatus;
    params.hide_label = state.hideLabels;
    params.hide_unconnected = state.hideUnconnected ? "1" : "";
    var link = el("a", { href: "/api/export?" + query(params), download: "" });
    document.body.appendChild(link);
    link.click();
    link.remove();
  }

  // -- start --------------------------------------------------------------------------------
  function restoreFromHash() {
    var params = new URLSearchParams(location.hash.slice(1));
    var starts = params.getAll("start");
    if (!starts.length) return Promise.resolve();
    draw.hops = Math.max(0, Math.min(3, Number(params.get("hops") || 1)));
    draw.direction = ["both", "out", "in"].indexOf(params.get("direction")) >= 0 ? params.get("direction") : "both";
    draw.mode = params.get("mode") === "3d" ? "3d" : "2d";
    var labels = params.getAll("label");
    draw.labels = labels.length ? labels.filter(function (l) { return allLabels.indexOf(l) >= 0; }) : null;
    starts.forEach(function (id) { ticked.set(id, { id: id }); });
    ["hops", "direction", "mode"].forEach(function (name) {
      var input = register.querySelector('input[name="' + name + '"][value="' + String(draw[name]) + '"]');
      if (input) input.checked = true;
    });
    exportBtn.textContent = "Export HTML (" + draw.mode.toUpperCase() + ")";
    return Promise.resolve();
  }

  function buildLabelBoxes() {
    labelBoxes.textContent = "";
    allLabels.forEach(function (label) {
      var input = el("input", { type: "checkbox", checked: !draw.labels || draw.labels.indexOf(label) >= 0 });
      input.addEventListener("change", function () {
        var on = Array.prototype.filter.call(labelBoxes.querySelectorAll("input"), function (i) { return i.checked; })
          .map(function (i) { return i.parentNode.textContent; });
        draw.labels = on.length === allLabels.length ? null : on;
        scheduleDraw();
      });
      labelBoxes.appendChild(el("label", {}, [input, label]));
    });
  }

  getJson("/api/info").then(function (info) {
    allLabels = info.labels;
    dbLine.textContent = info.database + ", " + plural(info.documents, "document");
    info.labels.forEach(function (label) { labelSel.appendChild(el("option", { value: label, text: label })); });
    return restoreFromHash();
  }).then(function () {
    buildLabelBoxes();
    tickedChanged();
    return loadList(true);
  }).catch(function (err) {
    dbLine.textContent = "Could not read the database: " + err.message;
  });
})();
