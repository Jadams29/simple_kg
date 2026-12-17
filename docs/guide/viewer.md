<!-- docs/guide/viewer.md -->
# Graph viewer

`simple-kg serve` opens the viewer in your browser. Tick documents in the list and the graph around
them is drawn straight away. **Export HTML** saves that graph as one file you can give to anyone: it
opens by double-clicking and works without internet.

```bash
uv run simple-kg serve                  # opens http://127.0.0.1:8765/
uv run simple-kg serve --port 9000      # another port
uv run simple-kg serve --no-browser     # print the address only
```

Stop it with Ctrl+C. The viewer only answers this computer and never changes the database. After an
`update`, refresh the page to see the new data.

## The document list (left)

- Every document in the database, 100 at a time (**Show more** loads the next ones).
- Search by ID or title; filter by processed / referenced-only and by label.
- Each row shows the status dot, ID, title, and how many references the document makes (**Out**)
  and receives (**In**).
- Tick documents to draw them; **Clear** unticks them all. Ticks are kept while you search.

## Drawing options (bottom left)

| Option | Meaning |
|---|---|
| Steps out | How far to go from the ticked documents (0 to 3; default 1) |
| Follow | References both ways, only those **made**, or only those **received** |
| Labels | Which reference labels to follow |
| View | 2D or 3D |

The address bar keeps your selection, so a refresh or a bookmark draws the same graph.
If more than 5,000 documents are in reach, the nearest and most connected are kept and the title
block says how many were left out.

## The graph (right)

- **Documents**: processed ones are solid blue dots, referenced-only ones are hollow orange rings.
  Bigger means referenced more often. Ticked documents have a double ring.
- **References**: arrows from the citing document to the cited one, coloured by label.
- **Hover** a document to highlight its direct connections. Names appear as you zoom in.
- **Click** a document for its details: title, author, dates, pages, file, and lists of
  **References** and **Referenced by** with label and pages. Click an ID in a list to jump to it.
  "N more not in this graph" counts references to documents outside the drawing.
- **Layers** (top left) is the legend and the filter: click a row to hide or show it.
  **Hide unconnected** hides documents left without a visible reference.
- **Find in this graph** searches the drawn documents by ID or title. **Fit to view** re-centres.
- The **title block** (bottom right) says what the graph is centred on, what is showing, and when and
  from which database it was made.

In 3D: left-drag rotates, the wheel zooms, right-drag pans.

## Export HTML

**Export HTML** downloads the graph on screen as `simple-kg-2d-….html` or `simple-kg-3d-….html`.
It holds exactly what is drawn (the same documents and references, with your hidden layers left out)
and nothing else from the database. The file is fully interactive: zoom, rotate, click, search and
filter all work. A 2D file is about 0.3 MB plus the data; a 3D file about 1.6 MB plus the data.

From Python, `KnowledgeGraph.render_graph(out_path, start=[...], hops=1, direction="both",
labels=None, mode="2d")` writes the same kind of file.

## Very large collections

The viewer draws the neighbourhood of the documents you tick, not all 40,000 at once. For a picture
of the whole collection, export GraphML (`simple-kg export -o graph.graphml`) and open it in Gephi.
