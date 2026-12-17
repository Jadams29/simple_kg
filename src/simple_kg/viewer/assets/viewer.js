// src/simple_kg/viewer/assets/viewer.js
// The serve page: select documents in the register, then generate a graph of them and their
// neighbours on demand (it never redraws by itself), abort a slow generation, export.
// Text from the database is always inserted with textContent.
(function () {
  "use strict";

  var PAGE = 100;
  var root = document.getElementById("viewer");
  var ticked = new Map();          // id -> {id, title, status}
  var listState = { q: "", status: "", label: "", offset: 0, total: 0, counts: {} };
  var draw = { hops: 1, direction: "both", labels: null, mode: "2d" };
  var allLabels = [];
  var view = null;                 // the mounted graph (SimpleKG.mount result)
  var filters = {};                // show/hide state carried across redraws
  var drawSeq = 0;
  var listSeq = 0;
  var inFlight = null;             // AbortController of the generation running now
  var drawnKey = null;             // selectionKey() of the graph on screen
  var MAX_HASH_STARTS = 200;       // longer selections are not kept in the address bar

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

  function readJson(r) {
    return r.json().then(function (body) {
      if (!r.ok) throw new Error(body.error || ("request failed (" + r.status + ")"));
      return body;
    });
  }

  function getJson(url) {
    return fetch(url, { headers: { Accept: "application/json" } }).then(readJson);
  }

  // POST the parameters as a form, so thousands of selected IDs do not overflow the URL.
  function post(url, params, signal) {
    return fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: query(params),
      signal: signal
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
  var outRange = rangeFilter("out", "Out", "References the document makes");
  var inRange = rangeFilter("in", "In", "References made to the document");
  var counts = el("div", { class: "kv-counts", hidden: true }, [outRange.node, inRange.node]);
  var list = el("ul", { class: "kv-list", "aria-label": "Documents" });
  var listNote = el("p", { class: "kv-note", hidden: true });
  var moreBtn = el("button", { type: "button", onclick: function () { loadList(false); } });
  var more = el("div", { class: "kv-more", hidden: true }, [moreBtn]);

  var selectAllBtn = el("button", { type: "button", class: "kv-link", text: "Select all", onclick: selectAll });
  var clearBtn = el("button", { type: "button", class: "kv-link", text: "Clear", hidden: true, onclick: clearTicks });
  var selectNote = el("span", { class: "kv-select-note", hidden: true, role: "status" });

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
  var exportBtn = el("button", { type: "button", class: "kv-link kv-export", disabled: true, onclick: exportHtml, text: "Export HTML (2D)" });
  var countLine = el("strong", { class: "kv-count", text: "No documents selected" });
  var staleLine = el("span", { class: "kv-stale", hidden: true });
  var generateBtn = el("button", { type: "button", class: "kv-generate", disabled: true, onclick: generate, text: "Generate graph" });
  var abortBtn = el("button", { type: "button", class: "kv-abort", disabled: true, onclick: abortGeneration, text: "Abort generation" });

  var register = el("aside", { class: "kv-register" }, [
    el("header", { class: "kv-head" }, [el("h1", { text: "Reference graph" }), dbLine]),
    el("div", { class: "kv-search" }, [search, el("div", { class: "kv-filters" }, [statusSel, labelSel]), counts]),
    el("div", { class: "kv-bulk" }, [selectAllBtn, clearBtn, selectNote]),
    el("div", { class: "kv-colhead", "aria-hidden": "true" }, [
      el("span"), el("span"), el("span", { text: "Document" }), el("span", { text: "Out" }), el("span", { text: "In" })
    ]),
    list, listNote, more,
    el("section", { class: "kv-draw", "aria-label": "Drawing options" }, [
      segmented("hops", "Steps out", [["0", "0"], ["1", "1"], ["2", "2"], ["3", "3"]], "1",
        function (v) { draw.hops = Number(v); selectionChanged(); }),
      segmented("direction", "Follow", [["both", "Both"], ["out", "Made", "References this document makes"],
        ["in", "Received", "References made to this document"]], "both",
        function (v) { draw.direction = v; selectionChanged(); }),
      el("div", { class: "kv-opt" }, [el("span", { text: "Labels" }), labelBoxes]),
      segmented("mode", "View", [["2d", "2D"], ["3d", "3D"]], "2d",
        function (v) { draw.mode = v; selectionChanged(); }),
      el("div", { class: "kv-action" }, [
        el("div", { class: "kv-status" }, [countLine, staleLine]),
        el("div", { class: "kv-buttons" }, [generateBtn, abortBtn]),
        exportBtn
      ])
    ])
  ]);

  var graphBox = el("div", { class: "kv-graph" });
  var EMPTY_TEXT = "Select documents in the list, then press Generate graph to draw them and the documents they connect to.";
  var emptyText = el("p", { text: EMPTY_TEXT });
  var empty = el("div", { class: "kv-empty" }, [emptyText]);
  var busy = el("div", { class: "kv-busy", hidden: true, role: "status", text: "Generating…" });
  var sheet = el("main", { class: "kv-sheet" }, [graphBox, empty, busy]);
  root.appendChild(el("div", { class: "kv" }, [register, sheet]));

  // -- reference-count filters ------------------------------------------------------------------
  // A two-handle slider with editable ends: show documents making (out) or receiving (in) between
  // min and max references. Ends left at 0 and the database maximum send no bound.
  // Above 60 the slider moves on a squared scale, so the low counts most documents have stay easy to pick.
  var countTimer = 0;
  function rangeFilter(dir, name, title) {
    var max = 0, a = 0, b = 0, steps = 1, power = 1;
    var lo = el("input", { type: "range", min: 0, value: 0, "aria-label": "Fewest " + name + " references" });
    var hi = el("input", { type: "range", min: 0, value: 0, "aria-label": "Most " + name + " references" });
    var minBox = el("input", { type: "number", min: 0, value: 0, "aria-label": "Fewest " + name + " references" });
    var maxBox = el("input", { type: "number", min: 0, value: 0, "aria-label": "Most " + name + " references" });
    var fill = el("span", { class: "kv-fill" });
    var node = el("div", { class: "kv-range", title: title }, [
      el("span", { class: "kv-range-name", text: name }), minBox, el("div", { class: "kv-track" }, [fill, lo, hi]), maxBox
    ]);
    function toVal(p) { return Math.round(max * Math.pow(p / steps, power)); }
    function toPos(v) { return max ? Math.round(steps * Math.pow(v / max, 1 / power)) : 0; }
    function render() {
      lo.value = toPos(a);
      hi.value = toPos(b);
      minBox.value = a;
      maxBox.value = b;
      var pa = steps ? lo.value / steps : 0, pb = steps ? hi.value / steps : 1;
      fill.style.left = "calc(8px + (100% - 16px) * " + pa + ")";
      fill.style.width = "calc((100% - 16px) * " + (pb - pa) + ")";
      lo.style.zIndex = pa > 0.5 ? 3 : 1;  // the low handle on top when both sit at the right end
      node.classList.toggle("is-set", a > 0 || b < max);
    }
    function changed() {
      listState.counts["min_" + dir] = a > 0 ? a : "";
      listState.counts["max_" + dir] = b < max ? b : "";
      clearTimeout(countTimer);
      countTimer = setTimeout(function () { loadList(true); }, 200);
    }
    lo.addEventListener("input", function () {
      if (Number(lo.value) > Number(hi.value)) lo.value = hi.value;
      a = Math.min(toVal(Number(lo.value)), b);
      render(); changed();
    });
    hi.addEventListener("input", function () {
      if (Number(hi.value) < Number(lo.value)) hi.value = lo.value;
      b = Math.max(toVal(Number(hi.value)), a);
      render(); changed();
    });
    function typed(box, isMin) {
      var v = Math.round(Number(box.value));
      if (box.value === "" || !isFinite(v)) v = isMin ? 0 : max;
      v = Math.max(0, Math.min(max, v));
      if (isMin) { a = v; if (b < a) b = a; } else { b = v; if (a > b) a = b; }
      render(); changed();
    }
    minBox.addEventListener("change", function () { typed(minBox, true); });
    maxBox.addEventListener("change", function () { typed(maxBox, false); });
    return {
      node: node,
      setMax: function (m) {
        max = m; a = 0; b = m;
        steps = m <= 60 ? Math.max(1, m) : 1000;
        power = m <= 60 ? 1 : 2;
        lo.max = hi.max = steps;
        minBox.max = maxBox.max = m;
        render();
      }
    };
  }

  function listParams() {
    var params = { q: listState.q, status: listState.status, label: listState.label };
    Object.keys(listState.counts).forEach(function (key) { params[key] = listState.counts[key]; });
    return params;
  }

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
    var params = listParams();
    params.offset = listState.offset;
    params.limit = PAGE;
    var url = "/api/documents?" + query(params);
    return getJson(url).then(function (page) {
      if (seq !== listSeq) return;
      if (reset) list.textContent = "";
      page.items.forEach(function (doc) { list.appendChild(docRow(doc)); });
      listState.total = page.total;
      listState.offset += page.items.length;
      updateSelectAllLabel();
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

  function syncRows() {
    Array.prototype.forEach.call(list.querySelectorAll(".kv-doc"), function (row) {
      var on = ticked.has(row.querySelector(".kv-id").textContent);
      row.classList.toggle("is-ticked", on);
      row.querySelector("input").checked = on;
    });
  }

  function clearTicks() {
    ticked.clear();
    syncRows();
    selectNote.hidden = true;
    tickedChanged();
  }

  // Select every document matching the list's current search and filters, loaded or not.
  function selectAll() {
    selectAllBtn.disabled = true;
    getJson("/api/document-ids?" + query(listParams()))
      .then(function (body) {
        var before = ticked.size;
        body.ids.forEach(function (id) { if (!ticked.has(id)) ticked.set(id, { id: id }); });
        syncRows();
        var added = ticked.size - before;
        selectNote.textContent = added ? "Added " + plural(added, "document") : "All already selected";
        selectNote.className = "kv-select-note";
        selectNote.hidden = false;
        tickedChanged();
      })
      .catch(function (err) {
        selectNote.textContent = "Could not select all: " + err.message;
        selectNote.className = "kv-select-note is-error";
        selectNote.hidden = false;
      })
      .then(function () { selectAllBtn.disabled = false; });
  }

  function updateSelectAllLabel() {
    var bounds = listState.counts;
    var filtered = listState.q || listState.status || listState.label ||
      Object.keys(bounds).some(function (key) { return bounds[key] !== ""; });
    selectAllBtn.textContent = (filtered ? "Select all matching" : "Select all") +
      " (" + listState.total.toLocaleString() + ")";
    selectAllBtn.hidden = listState.total === 0;
  }

  function tickedChanged() {
    clearBtn.hidden = ticked.size === 0;
    selectionChanged();
  }

  // -- drawing ------------------------------------------------------------------------------
  function selection() {
    return { start: Array.from(ticked.keys()), hops: draw.hops, direction: draw.direction, label: draw.labels };
  }

  function saveHash() {
    var params = selection();
    params.mode = draw.mode;
    var keep = ticked.size && ticked.size <= MAX_HASH_STARTS;
    history.replaceState(null, "", keep ? "#" + query(params) : location.pathname);
  }

  // What the Generate button would draw now; compared with what is on screen.
  function selectionKey() {
    var params = selection();
    params.start = params.start.slice().sort();
    params.mode = draw.mode;
    return JSON.stringify(params);
  }

  function blocker() {
    if (!ticked.size) return "Select at least one document.";
    if (draw.labels && !draw.labels.length) return "Tick at least one label to follow.";
    return "";
  }

  // Called after any change to the selection or the drawing options. Never draws.
  function selectionChanged() {
    var n = ticked.size;
    countLine.textContent = n ? plural(n, "document") + " selected" : "No documents selected";
    exportBtn.textContent = "Export HTML (" + draw.mode.toUpperCase() + ")";
    var why = blocker();
    generateBtn.disabled = !!why || !!inFlight;
    if (inFlight) staleLine.textContent = "";
    else if (why && n) staleLine.textContent = why;
    else if (view && drawnKey !== selectionKey()) staleLine.textContent = "Changed since last generated";
    else staleLine.textContent = "";
    staleLine.hidden = !staleLine.textContent;
    exportBtn.disabled = !view || !!inFlight;
    saveHash();
  }

  function showEmpty(text, isError) {
    if (view) { filters = view.state(); view.destroy(); view = null; drawnKey = null; }
    emptyText.textContent = text;
    emptyText.className = isError ? "is-error" : "";
    empty.hidden = false;
  }

  function setGenerating(controller, n) {
    inFlight = controller;
    busy.textContent = controller ? "Generating the graph for " + plural(n, "document") + "…" : "";
    busy.hidden = !controller;
    abortBtn.disabled = !controller;
    generateBtn.textContent = controller ? "Generating…" : "Generate graph";
    selectionChanged();
  }

  function generate() {
    if (inFlight || blocker()) return;
    var seq = ++drawSeq;
    var key = selectionKey();
    var params = selection();
    var mode = draw.mode;
    var controller = new AbortController();
    setGenerating(controller, params.start.length);
    post("/api/graph", params, controller.signal).then(readJson).then(function (data) {
      if (seq !== drawSeq) return;
      if (view) { filters = view.state(); view.destroy(); }
      empty.hidden = true;
      view = window.SimpleKG.mount(graphBox, data, { mode: mode, initial: filters, findPlaceholder: "Find in this graph" });
      drawnKey = key;
    }).catch(function (err) {
      if (seq !== drawSeq) return;
      if (err.name === "AbortError") return;
      showEmpty("Could not generate the graph: " + err.message, true);
    }).then(function () {
      if (seq === drawSeq) setGenerating(null, 0);
    });
  }

  // Stop waiting for the graph being generated; whatever was on screen stays there.
  function abortGeneration() {
    if (!inFlight) return;
    inFlight.abort();
    drawSeq++;
    setGenerating(null, 0);
    staleLine.textContent = "Generation aborted";
    staleLine.hidden = false;
  }

  function exportHtml() {
    if (!view) return;
    var state = view.state();
    var params = JSON.parse(drawnKey);  // export what is drawn, not what is ticked now
    params.hide_status = state.hideStatus;
    params.hide_label = state.hideLabels;
    params.hide_unconnected = state.hideUnconnected ? "1" : "";
    // A plain form post: the server answers with the file as an attachment, so the browser saves
    // it under the server's file name and this page stays as it is. (Building the file in the page
    // and freeing it after a moment could fail in browsers that scan downloads first, e.g. Edge.)
    var form = el("form", { method: "POST", action: "/api/export", hidden: true });
    Object.keys(params).forEach(function (key) {
      var value = params[key];
      (Array.isArray(value) ? value : [value]).forEach(function (v) {
        if (v !== null && v !== undefined && v !== "") form.appendChild(el("input", { type: "hidden", name: key, value: String(v) }));
      });
    });
    document.body.appendChild(form);
    form.submit();
    form.remove();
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
        selectionChanged();
      });
      labelBoxes.appendChild(el("label", {}, [input, label]));
    });
  }

  getJson("/api/info").then(function (info) {
    allLabels = info.labels;
    dbLine.textContent = info.database + ", " + plural(info.documents, "document");
    info.labels.forEach(function (label) { labelSel.appendChild(el("option", { value: label, text: label })); });
    outRange.setMax(info.max_out);
    inRange.setMax(info.max_in);
    counts.hidden = !(info.max_out || info.max_in);
    return restoreFromHash();
  }).then(function () {
    buildLabelBoxes();
    tickedChanged();
    return loadList(true);
  }).catch(function (err) {
    dbLine.textContent = "Could not read the database: " + err.message;
  });
})();
