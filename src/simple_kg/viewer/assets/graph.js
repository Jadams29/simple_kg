// src/simple_kg/viewer/assets/graph.js
// Shared drawing code for the viewer page and exported files (docs/specs/viewer.md §4).
// All text from the data is inserted with textContent (or escaped for the hover tooltip).
(function () {
  "use strict";

  var INK = "#1C2B3A";
  var PAPER = "#F3F5F7";
  var WHITE = "#FFFFFF";
  var STATUS = {
    ingested: { colour: "#1F5FA8", name: "Processed", kind: "Processed document" },
    referenced: { colour: "#B86B00", name: "Referenced only", kind: "Referenced only (no PDF processed)" }
  };
  // Muted drafting colours for reference labels; distinguishable for common colour-vision types.
  var LABEL_COLOURS = ["#0F7C78", "#8A4B8F", "#A86F00", "#5B6B7B", "#B04A2F", "#3D7A3A"];

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (key) {
      var value = attrs[key];
      if (key === "text") node.textContent = value;
      else if (key === "class") node.className = value;
      else if (key === "style") node.setAttribute("style", value);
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
    return (pages.length === 1 ? "Page " : "Pages ") + pages.join(", ");
  }

  function plural(n, word) {
    return n + " " + word + (n === 1 ? "" : "s");
  }

  function endId(end) {
    return typeof end === "object" ? end.id : end;
  }

  function day(value) {
    return value ? String(value).slice(0, 10) : null;
  }

  function mount(container, data, options) {
    var mode = options && options.mode === "3d" ? "3d" : "2d";
    var Factory = mode === "3d" ? window.ForceGraph3D : window.ForceGraph;
    var meta = data.meta || {};
    var nodes = data.nodes;
    var links = data.links;
    var byId = {};
    nodes.forEach(function (n) { byId[n.id] = n; });

    var labels = [];
    links.forEach(function (l) { if (labels.indexOf(l.label) < 0) labels.push(l.label); });
    labels.sort();
    var labelColour = {};
    labels.forEach(function (label, i) { labelColour[label] = LABEL_COLOURS[i % LABEL_COLOURS.length]; });

    // Show/hide state; options.initial carries it over when the viewer redraws.
    var initial = (options && options.initial) || {};
    var hiddenStatus = initial.hideStatus || [];
    var hiddenLabels = initial.hideLabels || [];
    var show = {
      labels: {},
      status: { ingested: hiddenStatus.indexOf("ingested") < 0, referenced: hiddenStatus.indexOf("referenced") < 0 },
      hideIsolated: !!initial.hideUnconnected
    };
    labels.forEach(function (label) { show.labels[label] = hiddenLabels.indexOf(label) < 0; });
    var placeholder = (options && options.findPlaceholder) || "Find a document by ID or title";
    var hovered = null;
    var hoverNeighbours = {};
    var selected = null;

    // -- page structure -----------------------------------------------------------------
    container.textContent = "";
    container.classList.add("skg");
    container.setAttribute("data-mode", mode);
    var stage = el("div", { class: "skg-stage" });
    var sheet = el("aside", { class: "skg-sheet", hidden: true, "aria-label": "Document details" });
    var searchBox = el("input", {
      type: "search", placeholder: placeholder, "aria-label": "Find a document in the graph"
    });
    var findMsg = el("p", { class: "skg-find-msg", hidden: true, role: "status" });
    var find = el("form", { class: "skg-find", role: "search", onsubmit: function (e) { e.preventDefault(); findDocument(searchBox.value); } }, [
      searchBox, el("button", { type: "submit", text: "Find" })
    ]);

    function row(glyph, name, n, checked, onChange, extraClass) {
      var input = el("input", { type: "checkbox", checked: checked, onchange: function () { onChange(input.checked); } });
      return el("label", { class: "skg-row" + (extraClass ? " " + extraClass : "") }, [
        input, glyph, el("span", { class: "skg-name", text: name }), el("span", { class: "skg-n", text: n == null ? "" : String(n) })
      ]);
    }
    function statusCount(status) {
      return nodes.filter(function (n) { return n.status === status; }).length;
    }
    function labelCount(label) {
      return links.filter(function (l) { return l.label === label; }).length;
    }
    var layers = el("section", { class: "skg-layers", "aria-label": "Layers" }, [
      el("h2", { text: "Documents" }),
      row(el("span", { class: "skg-glyph is-processed" }), STATUS.ingested.name, statusCount("ingested"), show.status.ingested,
        function (on) { show.status.ingested = on; refresh(); }),
      row(el("span", { class: "skg-glyph is-referenced" }), STATUS.referenced.name, statusCount("referenced"), show.status.referenced,
        function (on) { show.status.referenced = on; refresh(); }),
      labels.length ? el("h2", { text: "References" }) : null
    ].concat(labels.map(function (label) {
      return row(el("span", { class: "skg-glyph is-link", style: "--c:" + labelColour[label] }), label, labelCount(label), show.labels[label],
        function (on) { show.labels[label] = on; refresh(); });
    })).concat([
      el("div", { class: "skg-divider" }),
      row(el("span", { class: "skg-glyph is-switch" }), "Hide unconnected", null, show.hideIsolated,
        function (on) { show.hideIsolated = on; refresh(); }, "is-option")
    ]));

    var tools = el("div", { class: "skg-tools" }, [
      el("button", { type: "button", text: "Fit to view", onclick: function () { fit(500); } })
    ]);

    var showing = el("b");
    var starts = nodes.filter(function (n) { return n.start; }).map(function (n) { return n.id; });
    function cell(label, value, wide) {
      return el("div", { class: "skg-tb-cell" + (wide ? " skg-tb-wide" : "") }, [el("small", { text: label }), value]);
    }
    var titleblock = el("div", { class: "skg-titleblock", "aria-label": "About this graph" }, [
      el("div", { class: "skg-tb-cell skg-tb-title" }, [
        el("strong", { text: "Reference graph" }),
        el("span", { text: starts.length ? "Centred on " + starts.slice(0, 3).join(", ") +
          (starts.length > 3 ? " and " + (starts.length - 3).toLocaleString() + " more" : "") : "" })
      ]),
      cell("Showing", showing, true),
      cell("View", el("b", { text: mode === "3d" ? "3D" : "2D" })),
      cell("Made", el("b", { text: meta.made || "-" })),
      cell("Source", el("b", { text: meta.source || "-" }), true)
    ]);

    container.appendChild(stage);
    container.appendChild(find);
    container.appendChild(findMsg);
    container.appendChild(layers);
    container.appendChild(tools);
    container.appendChild(titleblock);
    container.appendChild(sheet);

    // -- visibility ---------------------------------------------------------------------
    function statusShown(n) { return show.status[n.status]; }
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
    function faded(n) {
      return hovered !== null && n !== hovered && !hoverNeighbours[n.id];
    }
    function linkFaded(l) {
      return hovered !== null && endId(l.source) !== hovered.id && endId(l.target) !== hovered.id;
    }

    // -- drawing ------------------------------------------------------------------------
    function radius(n) {
      var r = 4 + Math.min(10, Math.sqrt(n.in_total || 0) * 1.6);
      return n.status === "ingested" ? r : r * 0.85;
    }
    function alpha(hex, a) {
      var v = parseInt(hex.slice(1), 16);
      return "rgba(" + (v >> 16) + "," + ((v >> 8) & 255) + "," + (v & 255) + "," + a + ")";
    }

    var graph = new Factory(stage)
      .graphData({ nodes: nodes, links: links })
      .nodeId("id")
      .nodeLabel(function (n) {
        return "<b>" + escapeHtml(n.id) + "</b>" + (n.title ? "<br>" + escapeHtml(n.title) : "");
      })
      .linkLabel(function (l) { return escapeHtml(l.label + ": " + pagesText(l.pages).toLowerCase()); })
      .nodeVisibility(nodeShown)
      .linkVisibility(linkDrawn)
      .onNodeClick(function (n) { select(n, false); })
      .onBackgroundClick(function () { select(null); });

    if (mode === "2d") {
      graph
        .nodeRelSize(1)
        .nodeVal(function (n) { return size2d(n) * size2d(n); })
        .linkColor(function (l) { return alpha(labelColour[l.label], linkFaded(l) ? 0.12 : 0.75); })
        .linkWidth(function (l) { return hovered && !linkFaded(l) ? 1.8 : 1; })
        .linkDirectionalArrowLength(5)
        .linkDirectionalArrowRelPos(1)
        .nodeCanvasObjectMode(function () { return "replace"; })
        .nodeCanvasObject(drawNode2d)
        .nodePointerAreaPaint(function (n, colour, ctx, scale) {
          ctx.fillStyle = colour;
          ctx.beginPath();
          ctx.arc(n.x, n.y, hitRadius(n, scale), 0, 2 * Math.PI);
          ctx.fill();
        })
        .onNodeHover(function (n) {
          hovered = n || null;
          hoverNeighbours = {};
          if (hovered) {
            links.forEach(function (l) {
              var s = endId(l.source), t = endId(l.target);
              if (s === hovered.id) hoverNeighbours[t] = true;
              if (t === hovered.id) hoverNeighbours[s] = true;
            });
          }
          stage.style.cursor = n ? "pointer" : "";
        });
    } else {
      graph
        .backgroundColor(PAPER)
        .nodeRelSize(1)
        // 3D sizes are volumes: radius = cube root of the value.
        .nodeVal(function (n) { return Math.pow(sphereRadius(n), 3); })
        .nodeColor(function (n) { return STATUS[n.status].colour; })
        .nodeOpacity(1)
        .nodeResolution(16)
        .linkColor(function (l) { return labelColour[l.label]; })
        .linkOpacity(0.55)
        .linkDirectionalArrowLength(3)
        .linkDirectionalArrowRelPos(1)
        .linkDirectionalArrowColor(function (l) { return labelColour[l.label]; });
    }
    if (mode === "2d") layout2d();
    else layout3d();

    // 2D layout: the library's default forces suit small dots, not discs up to ~18 units across, so
    // nodes piled on top of each other. Bigger nodes repel harder (capped in range so separate
    // clusters do not drift apart), links are at least as long as their two discs need, and a
    // collision force keeps discs from overlapping.
    function layout2d() {
      graph.d3Force("charge").strength(function (n) { return -40 - 6 * size2d(n); }).distanceMax(500);
      graph.d3Force("link").distance(function (l) {
        return size2d(byId[endId(l.source)]) + size2d(byId[endId(l.target)]) + 24;
      });
      graph.d3Force("collide", collideForce(function (n) { return size2d(n) + 3; }, 0.7));
    }

    // 3D layout: by default every node repels every other at any range, so a document with no
    // references was pushed out by the whole graph, far from the rest, and fitting the view to it
    // made everything tiny. Repulsion is capped in range and unconnected documents are pulled
    // gently toward the centre, so they settle in a loose shell just around the connected ones.
    function layout3d() {
      var linked = {};
      links.forEach(function (l) { linked[endId(l.source)] = true; linked[endId(l.target)] = true; });
      graph.d3Force("charge").distanceMax(300);
      graph.d3Force("unconnected", pullForce(function (n) { return !linked[n.id]; }, 0.02));
    }

    // A d3-style force pulling the chosen nodes toward the origin, in proportion to their distance.
    function pullForce(applies, strength) {
      var list = [];
      function force(alpha) {
        var k = strength * alpha;
        list.forEach(function (n) {
          if (!applies(n)) return;
          n.vx -= n.x * k;
          n.vy -= n.y * k;
          if (n.z !== undefined) n.vz -= n.z * k;
        });
      }
      force.initialize = function (nodes) { list = nodes; };
      return force;
    }

    // A d3-style force pushing apart any two nodes closer than the sum of their radii. Nodes are
    // bucketed in a grid of cells as wide as the largest pair, so each checks only nearby nodes.
    function collideForce(radiusOf, strength) {
      var list = [];
      function force() {
        var maxR = 1;
        list.forEach(function (n) { maxR = Math.max(maxR, radiusOf(n)); });
        var cell = 2 * maxR;
        var grid = {};
        list.forEach(function (n) {
          var key = Math.floor(n.x / cell) + "," + Math.floor(n.y / cell);
          (grid[key] || (grid[key] = [])).push(n);
        });
        list.forEach(function (a) {
          var cx = Math.floor(a.x / cell), cy = Math.floor(a.y / cell), ra = radiusOf(a);
          for (var dx = -1; dx <= 1; dx++) {
            for (var dy = -1; dy <= 1; dy++) {
              var near = grid[(cx + dx) + "," + (cy + dy)];
              if (!near) continue;
              for (var i = 0; i < near.length; i++) {
                var b = near[i];
                if (b.index <= a.index) continue;
                var x = (a.x + a.vx) - (b.x + b.vx), y = (a.y + a.vy) - (b.y + b.vy);
                var min = ra + radiusOf(b), d2 = x * x + y * y;
                if (d2 >= min * min) continue;
                if (d2 === 0) { x = Math.random() - 0.5; y = Math.random() - 0.5; d2 = x * x + y * y; }
                var d = Math.sqrt(d2), push = (min - d) / d * strength * 0.5;
                a.vx += x * push; a.vy += y * push;
                b.vx -= x * push; b.vy -= y * push;
              }
            }
          }
        });
      }
      force.initialize = function (nodes) { list = nodes; };
      return force;
    }

    // 3D mouse targets: each node sphere gets an invisible, larger sphere as a child, resized every
    // frame to cover the node plus a margin and never less than HIT_MIN_PX on screen. three.js is
    // not exposed by the bundle, so the classes are borrowed from the first node mesh drawn.
    var hitLoop = 0;
    var hitGeometry = null;
    var hitMaterial = null;
    // Small spheres have a floor so the least-referenced documents stay visible in a big graph.
    function sphereRadius(n) {
      var floor = n.status === "ingested" ? 3 : 2.6;
      return Math.max(floor, radius(n) * (n.start ? 0.7 : 0.55));
    }
    function updateHitTargets3d() {
      var cam = graph.camera();
      var perPx = 2 * Math.tan((cam.fov || 50) * Math.PI / 360) / Math.max(1, stage.clientHeight);
      nodes.forEach(function (n) {
        var o = n.__threeObj;
        if (!o || !o.geometry || !o.material) return;
        if (!o.__hit || o.__hit.parent !== o) {
          if (!hitGeometry) {
            hitGeometry = new o.geometry.constructor(1, 10, 8);
            hitMaterial = new o.material.constructor({ transparent: true, opacity: 0, depthWrite: false });
            hitMaterial.colorWrite = false;
          }
          o.__hit = new o.constructor(hitGeometry, hitMaterial);
          o.add(o.__hit);
        }
        var dist = Math.hypot((n.x || 0) - cam.position.x, (n.y || 0) - cam.position.y, (n.z || 0) - cam.position.z);
        var r = Math.max(sphereRadius(n) * 1.2, HIT_MIN_PX * dist * perPx);
        o.__hit.scale.setScalar(r / (o.scale.x || 1));
      });
      hitLoop = requestAnimationFrame(updateHitTargets3d);
    }

    // The mouse target: everything drawn for the node plus a margin, and never smaller than
    // HIT_MIN_PX on screen, so a node stays easy to point at when zoomed far out.
    var HIT_MIN_PX = 8;
    function hitRadius(n, scale) {
      var px = 1 / scale;
      var drawn = n === selected ? selectedRingRadius(n, px) : size2d(n);
      return Math.max(drawn + 2 * px, HIT_MIN_PX * px);
    }

    // 2D nodes look like the 3D ones: solid discs in the status colour, ticked documents larger,
    // and no names on the canvas: the hover tooltip shows ID and title, as in 3D.
    function size2d(n) { return radius(n) * (n.start ? 1.27 : 1); }
    function selectedRingRadius(n, px) { var r = size2d(n); return r + Math.max(r * 0.35, 2 * px); }

    // Only the selected document has a ring, sized from the disc so the two keep their
    // proportions at every zoom. A hairline paper edge, inside the radius, keeps overlapping
    // discs apart.
    function drawNode2d(n, ctx, scale) {
      var r = size2d(n);
      var px = 1 / scale;
      ctx.save();
      ctx.globalAlpha = faded(n) ? 0.18 : 1;
      ctx.beginPath();
      ctx.arc(n.x, n.y, r, 0, 2 * Math.PI);
      ctx.fillStyle = STATUS[n.status].colour;
      ctx.fill();
      var w = Math.min(1 * px, r * 0.15);
      ctx.beginPath();
      ctx.arc(n.x, n.y, r - w / 2, 0, 2 * Math.PI);
      ctx.lineWidth = w;
      ctx.strokeStyle = WHITE;
      ctx.stroke();
      if (n === selected) {
        ctx.beginPath();
        ctx.arc(n.x, n.y, selectedRingRadius(n, px), 0, 2 * Math.PI);
        ctx.lineWidth = 2 * px;
        ctx.strokeStyle = INK;
        ctx.stroke();
      }
      ctx.restore();
    }

    function resize() {
      graph.width(stage.clientWidth).height(stage.clientHeight);
    }
    var observer = window.ResizeObserver ? new ResizeObserver(resize) : null;
    if (observer) observer.observe(stage);
    else window.addEventListener("resize", resize);
    resize();
    function fit(ms) {
      // Leave room for the layers panel and title block floating over the drawing.
      graph.zoomToFit(ms, 120);
      // A small graph would fill the screen with huge dots; stop at a readable scale.
      if (mode === "2d") {
        setTimeout(function () { if (graph.zoom() > 2.2) graph.zoom(2.2, 300); }, ms + 30);
      }
    }
    var fitTimer = setTimeout(function () { fit(500); }, 1400);
    if (mode === "3d") hitLoop = requestAnimationFrame(updateHitTargets3d);

    function refresh() {
      computeConnected();
      graph.nodeVisibility(nodeShown).linkVisibility(linkDrawn);
      var shownNodes = nodes.filter(nodeShown).length;
      var shownLinks = links.filter(linkDrawn).length;
      var text = plural(shownNodes, "document") + ", " + plural(shownLinks, "reference");
      if (shownNodes < nodes.length || shownLinks < links.length) text += " (filtered from " + nodes.length + " and " + links.length + ")";
      if (data.left_out) text += ". " + data.left_out + " more within reach were left out.";
      showing.textContent = text;
    }
    refresh();

    // -- details sheet ------------------------------------------------------------------
    function focusOn(n) {
      if (mode === "3d") {
        var ratio = 1 + 140 / Math.max(1, Math.hypot(n.x || 0, n.y || 0, n.z || 0));
        graph.cameraPosition({ x: (n.x || 0) * ratio, y: (n.y || 0) * ratio, z: (n.z || 0) * ratio }, n, 700);
      } else {
        graph.centerAt(n.x, n.y, 700);
        graph.zoom(Math.max(graph.zoom(), 2.5), 700);
      }
    }

    function refSection(title, items, more) {
      var list = el("ol", { class: "skg-refs" }, items.map(function (item) {
        return el("li", {}, [
          el("button", { type: "button", class: "skg-ref-id", text: item.id, onclick: function () { select(byId[item.id], true); } }),
          el("span", { class: "skg-ref-label" }, [el("i", { style: "--c:" + labelColour[item.label] }), item.label]),
          el("span", { class: "skg-ref-pages", text: pagesText(item.pages) })
        ]);
      }));
      return el("section", {}, [
        el("h3", {}, [title, el("span", { text: String(items.length + Math.max(0, more)) })]),
        items.length ? list : el("p", { class: "skg-empty", text: more > 0 ? "None in this graph." : "None." }),
        more > 0 ? el("p", { class: "skg-note", text: plural(more, "more document reference") + " not in this graph." }) : null
      ]);
    }

    function select(n, move) {
      selected = n || null;
      if (!n) {
        sheet.hidden = true;
        container.classList.remove("has-sheet");
        return;
      }
      var out = links.filter(function (l) { return endId(l.source) === n.id; })
        .map(function (l) { return { id: endId(l.target), label: l.label, pages: l.pages }; });
      var inc = links.filter(function (l) { return endId(l.target) === n.id; })
        .map(function (l) { return { id: endId(l.source), label: l.label, pages: l.pages }; });
      var details = [
        ["Author", n.author], ["Created", day(n.created)], ["Modified", day(n.modified)],
        ["Pages", n.page_count], ["Labels", n.labels.join(", ")], ["File", n.path]
      ];
      sheet.textContent = "";
      sheet.appendChild(el("button", {
        type: "button", class: "skg-close", "aria-label": "Close details", text: "×", onclick: function () { select(null); }
      }));
      sheet.appendChild(el("p", { class: "skg-kind" }, [
        el("span", { class: "skg-glyph " + (n.status === "ingested" ? "is-processed" : "is-referenced") }),
        STATUS[n.status].kind
      ]));
      sheet.appendChild(el("h2", { text: n.id }));
      sheet.appendChild(el("p", { class: "skg-doc-title" + (n.title ? "" : " is-empty"), text: n.title || "No title in the PDF" }));
      sheet.appendChild(el("dl", {}, details.reduce(function (acc, d) {
        if (d[1] == null || d[1] === "") return acc;
        acc.push(el("dt", { text: d[0] }));
        acc.push(el("dd", { class: d[0] === "File" ? "is-path" : "", text: String(d[1]) }));
        return acc;
      }, [])));
      sheet.appendChild(refSection("References", out, (n.out_total || 0) - out.length));
      sheet.appendChild(refSection("Referenced by", inc, (n.in_total || 0) - inc.length));
      sheet.hidden = false;
      container.classList.add("has-sheet");
      sheet.scrollTop = 0;
      if (move) setTimeout(function () { focusOn(n); }, 250);  // after the drawing area has narrowed
    }

    function findDocument(query) {
      var q = String(query || "").trim().toLowerCase();
      findMsg.hidden = true;
      if (!q) return;
      var match = nodes.filter(function (n) { return n.id.toLowerCase() === q; })[0] ||
        nodes.filter(function (n) {
          return n.id.toLowerCase().indexOf(q) >= 0 || (n.title || "").toLowerCase().indexOf(q) >= 0;
        })[0];
      if (!match) {
        findMsg.textContent = "No document in this graph matches “" + query.trim() + "”.";
        findMsg.hidden = false;
        return;
      }
      select(match, true);
    }

    function onKey(e) {
      if (e.key === "Escape" && selected) select(null);
    }
    document.addEventListener("keydown", onKey);

    function state() {
      return {
        hideStatus: Object.keys(show.status).filter(function (s) { return !show.status[s]; }),
        hideLabels: labels.filter(function (label) { return !show.labels[label]; }),
        hideUnconnected: show.hideIsolated
      };
    }

    function destroy() {
      clearTimeout(fitTimer);
      cancelAnimationFrame(hitLoop);
      if (hitGeometry) { hitGeometry.dispose(); hitMaterial.dispose(); }
      document.removeEventListener("keydown", onKey);
      if (observer) observer.disconnect();
      else window.removeEventListener("resize", resize);
      graph.pauseAnimation();
      if (graph._destructor) graph._destructor();
      container.textContent = "";
      container.classList.remove("skg", "has-sheet");
    }

    return { graph: graph, select: select, find: findDocument, refresh: refresh, state: state, destroy: destroy };
  }

  window.SimpleKG = { mount: mount };
})();
