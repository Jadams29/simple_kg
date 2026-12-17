// src/simple_kg/viewer/assets/graph.js
// Shared drawing code for the viewer page and exported files (docs/specs/viewer.md §4).
// All text from the data is inserted with textContent (or escaped for the hover tooltip).
(function () {
  "use strict";

  // Okabe-Ito colours: distinguishable with common colour-vision deficiencies.
  var STATUS = {
    ingested: { colour: "#0072B2", name: "Processed" },
    referenced: { colour: "#E69F00", name: "Referenced only" }
  };
  var LABEL_COLOURS = ["#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#999999", "#F0E442", "#000000"];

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

  function escapeHtml(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function pagesText(pages) {
    return (pages.length === 1 ? "page " : "pages ") + pages.join(", ");
  }

  function endId(end) {
    return typeof end === "object" ? end.id : end;
  }

  function mount(container, data, options) {
    var mode = options && options.mode === "3d" ? "3d" : "2d";
    var Factory = mode === "3d" ? window.ForceGraph3D : window.ForceGraph;
    var nodes = data.nodes;
    var links = data.links;
    var byId = {};
    nodes.forEach(function (n) { byId[n.id] = n; });

    var labels = [];
    links.forEach(function (l) { if (labels.indexOf(l.label) < 0) labels.push(l.label); });
    labels.sort();
    var labelColour = {};
    labels.forEach(function (label, i) { labelColour[label] = LABEL_COLOURS[i % LABEL_COLOURS.length]; });

    var show = { labels: {}, status: { ingested: true, referenced: true }, hideIsolated: false };
    labels.forEach(function (label) { show.labels[label] = true; });

    // -- layout ---------------------------------------------------------------------
    container.textContent = "";
    container.classList.add("skg");
    var stage = el("div", { class: "skg-stage" });
    var panel = el("aside", { class: "skg-panel", hidden: true, "aria-live": "polite" });
    var count = el("span", { class: "skg-count" });
    var searchBox = el("input", { type: "search", placeholder: "Find ID or title", "aria-label": "Find a document" });
    var searchMsg = el("span", { class: "skg-msg" });

    function checkbox(text, colour, checked, onChange) {
      var input = el("input", { type: "checkbox", checked: checked, onchange: function () { onChange(input.checked); } });
      return el("label", { class: "skg-check" }, [
        input,
        colour ? el("span", { class: "skg-swatch", style: "background:" + colour }) : null,
        text
      ]);
    }

    var filters = el("div", { class: "skg-filters" }, [
      el("strong", { text: "Documents" }),
      checkbox(STATUS.ingested.name, STATUS.ingested.colour, true, function (on) { show.status.ingested = on; refresh(); }),
      checkbox(STATUS.referenced.name, STATUS.referenced.colour, true, function (on) { show.status.referenced = on; refresh(); }),
      checkbox("Hide unconnected", null, false, function (on) { show.hideIsolated = on; refresh(); }),
      el("strong", { text: "References" })
    ].concat(labels.map(function (label) {
      return checkbox(label, labelColour[label], true, function (on) { show.labels[label] = on; refresh(); });
    })));

    var toolbar = el("div", { class: "skg-toolbar" }, [
      el("form", { class: "skg-search", onsubmit: function (e) { e.preventDefault(); find(searchBox.value); } }, [
        searchBox, el("button", { type: "submit", text: "Find" })
      ]),
      searchMsg,
      el("button", { type: "button", text: "Fit to screen", onclick: function () { graph.zoomToFit(600, 40); } }),
      count
    ]);
    var meta = el("div", { class: "skg-meta", text: data.meta ? data.meta : "" });
    var side = el("div", { class: "skg-side" }, [filters, meta]);
    container.appendChild(toolbar);
    container.appendChild(el("div", { class: "skg-body" }, [side, stage, panel]));

    // -- visibility -------------------------------------------------------------------
    function statusShown(n) {
      return show.status[n.status];
    }
    function linkShown(l) {
      return show.labels[l.label] && statusShown(byId[endId(l.source)]) && statusShown(byId[endId(l.target)]);
    }
    var connected = {};
    function computeConnected() {
      connected = {};
      links.forEach(function (l) {
        if (linkShown(l)) { connected[endId(l.source)] = true; connected[endId(l.target)] = true; }
      });
    }
    function nodeShown(n) {
      return statusShown(n) && (!show.hideIsolated || n.start || connected[n.id] === true);
    }
    function linkDrawn(l) {
      return linkShown(l) && nodeShown(byId[endId(l.source)]) && nodeShown(byId[endId(l.target)]);
    }

    // -- graph ------------------------------------------------------------------------
    function size(n) {
      return (n.status === "ingested" ? 2 : 1) + Math.sqrt(n.in_total || 0) * 1.5;
    }
    var graph = new Factory(stage)
      .graphData({ nodes: nodes, links: links })
      .nodeId("id")
      .nodeVal(size)
      .nodeColor(function (n) { return STATUS[n.status].colour; })
      .nodeLabel(function (n) { return escapeHtml(n.id) + (n.title ? " — " + escapeHtml(n.title) : ""); })
      .linkColor(function (l) { return labelColour[l.label]; })
      .linkLabel(function (l) { return escapeHtml(l.label + ", " + pagesText(l.pages)); })
      .linkDirectionalArrowLength(mode === "3d" ? 3.5 : 5)
      .linkDirectionalArrowRelPos(1)
      .nodeVisibility(nodeShown)
      .linkVisibility(linkDrawn)
      .onNodeClick(function (n) { select(n); })
      .onBackgroundClick(function () { select(null); });
    if (mode === "2d") {
      graph
        .nodeCanvasObjectMode(function (n) { return n.start ? "after" : undefined; })
        .nodeCanvasObject(function (n, ctx, scale) {
          var r = Math.sqrt(size(n)) * graph.nodeRelSize() + 2 / scale;
          ctx.beginPath();
          ctx.arc(n.x, n.y, r, 0, 2 * Math.PI);
          ctx.lineWidth = 2 / scale;
          ctx.strokeStyle = "#222";
          ctx.stroke();
        });
    }

    function resize() {
      graph.width(stage.clientWidth).height(stage.clientHeight);
    }
    // Follow the drawing area itself (window resizes and the details panel opening/closing).
    if (window.ResizeObserver) new ResizeObserver(resize).observe(stage);
    else window.addEventListener("resize", resize);
    resize();
    setTimeout(function () { graph.zoomToFit(600, 40); }, 1200);

    function refresh() {
      computeConnected();
      graph.nodeVisibility(nodeShown).linkVisibility(linkDrawn);
      var shownNodes = nodes.filter(nodeShown).length;
      var shownLinks = links.filter(linkDrawn).length;
      count.textContent = shownNodes + " of " + nodes.length + " documents, " + shownLinks + " of " +
        links.length + " references" + (data.left_out ? " (" + data.left_out + " more within reach left out)" : "");
    }
    refresh();

    // -- details panel ----------------------------------------------------------------
    function focus(n) {
      if (mode === "3d") {
        var ratio = 1 + 120 / Math.max(1, Math.hypot(n.x || 0, n.y || 0, n.z || 0));
        graph.cameraPosition({ x: (n.x || 0) * ratio, y: (n.y || 0) * ratio, z: (n.z || 0) * ratio }, n, 800);
      } else {
        graph.centerAt(n.x, n.y, 800);
        graph.zoom(4, 800);
      }
    }

    function refList(title, items, more) {
      var list = el("ul", { class: "skg-refs" }, items.map(function (item) {
        return el("li", {}, [
          el("button", { type: "button", class: "skg-link", text: item.id, onclick: function () { select(byId[item.id], true); } }),
          " " + item.label + ", " + pagesText(item.pages)
        ]);
      }));
      return el("section", {}, [
        el("h3", { text: title + " (" + items.length + ")" }),
        items.length ? list : el("p", { class: "skg-none", text: "None in this graph." }),
        more > 0 ? el("p", { class: "skg-more", text: more + " more not in this graph" }) : null
      ]);
    }

    function select(n, move) {
      if (!n) { panel.hidden = true; return; }
      var out = links.filter(function (l) { return endId(l.source) === n.id; })
        .map(function (l) { return { id: endId(l.target), label: l.label, pages: l.pages }; });
      var inc = links.filter(function (l) { return endId(l.target) === n.id; })
        .map(function (l) { return { id: endId(l.source), label: l.label, pages: l.pages }; });
      var rows = [
        ["Status", STATUS[n.status].name], ["Labels", n.labels.join(", ")], ["Title", n.title],
        ["Author", n.author], ["Created", n.created], ["Modified", n.modified],
        ["Pages", n.page_count], ["File", n.path]
      ];
      panel.textContent = "";
      panel.appendChild(el("button", { type: "button", class: "skg-close", "aria-label": "Close", text: "×", onclick: function () { select(null); } }));
      panel.appendChild(el("h2", { text: n.id }));
      panel.appendChild(el("dl", {}, rows.reduce(function (acc, row) {
        acc.push(el("dt", { text: row[0] }));
        acc.push(el("dd", { text: row[1] == null || row[1] === "" ? "-" : String(row[1]) }));
        return acc;
      }, [])));
      panel.appendChild(refList("References out", out, (n.out_total || 0) - out.length));
      panel.appendChild(refList("Referenced by", inc, (n.in_total || 0) - inc.length));
      panel.hidden = false;
      if (move) setTimeout(function () { focus(n); }, 50);  // after the stage has resized
    }

    function find(query) {
      var q = String(query || "").trim().toLowerCase();
      searchMsg.textContent = "";
      if (!q) return;
      var match = nodes.filter(function (n) { return n.id.toLowerCase() === q; })[0] ||
        nodes.filter(function (n) {
          return n.id.toLowerCase().indexOf(q) >= 0 || (n.title || "").toLowerCase().indexOf(q) >= 0;
        })[0];
      if (!match) { searchMsg.textContent = "Not in this graph"; return; }
      select(match, true);
    }

    return { graph: graph, select: select, find: find, refresh: refresh };
  }

  window.SimpleKG = { mount: mount };
})();
