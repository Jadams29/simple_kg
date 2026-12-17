<!-- docs/specs/viewer.md -->
# Spec: Graph viewer

**Status:** approved · **Step:** 7 · **Tests:** `tests/test_viewer.py`, `tests/test_serve.py`,
`tests/test_cli.py`

## 1. Purpose
Explore the reference graph in a browser: pick documents from a list, draw them and their neighbours,
click for details, and export what is on screen as a single HTML file someone else can open.
Everything works without internet. Drawing uses [force-graph](https://github.com/vasturiano/force-graph)
(2D) and [3d-force-graph](https://github.com/vasturiano/3d-force-graph) (3D), both MIT licensed, shipped
inside the package (downloaded once from npm during development, never at run time).

## 2. How it is used
| How | What you get |
|---|---|
| `simple-kg serve` | The **viewer**: a local page with the document list and live drawing (§3) |
| **Export HTML** button in the viewer | A **standalone file** of the graph on screen, 2D or 3D (§4) |

## 3. The viewer (`simple-kg serve`)
```text
simple-kg serve [--port 8765] [--no-browser]
```
- Starts a small web server **on this computer only** (127.0.0.1) and opens the default browser.
  Stop it with Ctrl+C. Uses Python's built-in web server: no new packages.
- **Read-only**: it never changes the database. It shows the data as it was when the page asked, so
  after an `update` a refresh shows the new data.
- **Left side: the document list**
    - Every document in the database, loaded a page at a time (fine for 40,000+).
    - Search by ID or title; filter by label and by processed / referenced-only.
    - Filter by reference counts: two-handle sliders (with editable number boxes at each end) for
      references out and references in, each giving a minimum and a maximum. The range runs from 0 to
      the largest count in the database (`max_out` / `max_in` from `/api/info`); above 60 the slider
      moves on a squared scale so low counts stay easy to pick. Ends left at 0 and the maximum send no
      bound. Counts are rows of the edges table, the same as the list's Out and In columns.
      Request parameters: `min_out`, `max_out`, `min_in`, `max_in` (whole numbers ≥ 0; empty means no bound)
      on `/api/documents` and `/api/document-ids`.
    - Each row: ID, title, status colour, number of references out and in.
    - Tick documents to select them; "Clear" unticks all.
    - "Select all" selects every document matching the current search and filters, loaded or not.
- **Drawing options**: hops (default 1), direction (references made, received, or both; default both),
  labels to follow (default all), and a 2D / 3D switch.
- **Generate graph** draws the graph for the current selection and options. Nothing redraws on its own:
  selecting documents or changing an option only updates the selected-documents count shown next to
  the button and marks the graph on screen as out of date.
- **Abort generation** cancels a graph still being generated; the previous graph (if any) stays.
- **Right side: the graph**, drawn for the selected documents plus everything within the chosen hops, as
  described in §4 "What the graph shows". Ticked documents are drawn larger so they stand out.
- If a selection would draw more than 5,000 documents, the nearest are kept (fewest hops first, then
  most connections) and the page says how many were left out.
- **Export HTML** button: downloads an interactive 2D or 3D HTML file (§4), in the mode it was generated in,
  containing exactly the graph drawn in the viewer: the same documents, references and details, with the
  current filters applied. Not a picture: the file can be rotated, zoomed, clicked, searched and filtered.
  Example: tick A and B; the viewer draws A, B and the documents they reference or are referenced by
  (1 step out); the export contains those same documents and nothing else.
- **Requests**: GET everywhere; `/api/graph` and `/api/export` also accept POST with the same
  parameters as a form body (up to 8 MB), so a selection of thousands of documents fits.
  `/api/document-ids` returns every ID matching the list filters, for "Select all".
  POST never changes the database either.
- **Security**: only accepts connections from this computer and only answers requests addressed to
  `localhost`/`127.0.0.1` (blocks a known browser trick for reaching local servers from websites).

## 4. The standalone file (2D or 3D)
One `.html` file that opens by double-clicking, with no internet, no server and no Python.
A 2D file contains only the 2D library; a 3D file only the 3D library.

**It contains only the graph drawn in the viewer**: those documents, the references between them, and
those documents' details. Nothing else from the database is included.

**What the graph shows** (same in the viewer and in the file):
- **Documents** are dots:
    - **Processed (ingested)**: blue, filled.
    - **Referenced only** (mentioned but no PDF processed, or PDF gone): orange, smaller.
    - Colours distinguishable for colour-blind viewers; a legend says which is which.
    - Size grows with how often the document is referenced. Hover shows ID and title.
    - 2D layout: repulsion grows with node size (limited in range), links are at least as long as
      their two discs need, and a collision force keeps discs from overlapping.
    - 2D matches 3D: solid discs in the status colour (a hairline paper edge keeps overlapping discs
      apart), no rings except a dark one around the document whose details are open, sized from the disc
      so it keeps its proportions at every zoom. In 2D and 3D the hover target covers the drawn node plus a margin and is never
      smaller than 8 screen pixels in radius (in 3D an invisible sphere around each node, resized
      every frame for its distance from the camera).
    - 3D layout: repulsion is limited in range and documents with no references are pulled gently toward
      the centre, so they sit in a loose shell just outside the connected ones instead of far away;
      spheres have a minimum size so the least-referenced documents stay visible.
    - No document names are drawn on the graph in 2D or 3D, so large graphs stay readable; the hover
      tooltip and the details panel name documents.
- **References** are arrows from the citing document to the cited one, coloured by label (legend).
- **Clicking a document** opens a side panel:
    - ID, status, labels, title, author, created, modified, page count, file path.
    - **References out**: each target with label and pages.
    - **Referenced by**: each source document with label and pages.
    - Lists cover the documents in the graph; if the database had more, the panel says
      "N more not in this graph".
    - Clicking an ID in a list jumps to that document.
- **Controls in the file**: search box (ID or title, among the documents in the file), show/hide each
  label and each status, "fit to screen", and a note of when and from which database it was made.
- **Safety**: data is embedded as JSON with `<`, `>` and `&` escaped, so a title cannot break the
  page; the file makes no network requests.
- **Size**: about 0.2 MB (2D) or 1.3 MB (3D) for the library, plus about 1 MB per 5,000 documents.

## 5. Python
The button uses `kg.render_graph(out_path, start=[...], hops=1, direction="both", labels=None,
mode="2d")`, which Python users can also call directly. There is no separate command for it.

## 6. Tests
- Selection: start / hops / direction / labels / max-nodes on a small graph (exact documents and
  references), including the "N more not in this graph" counts.
- Standalone file: embedded JSON parses back to the expected graph; only the selected documents'
  details are present; `</script>` in a title is escaped; no `http(s)://` loads; 2D file has only
  the 2D library, 3D only the 3D library.
- Server: document list paging/search/filters, graph and export answers, refuses non-local Host headers,
  no request can change the database.
- CLI: `serve --no-browser` starts and stops.
- `render_graph`: writes the file, unknown start ID raises an error, warning when capped.
- Browser check of the real viewer and both exported files (tick, draw, click, filter, search, export)
  before calling the step done.

## 7. Out of scope
Editing the graph from the page, saving layouts, access from other computers, PDF links.
