<!-- docs/guide/viewer.md -->
# Graph viewer

`simple-kg serve` opens the viewer in your browser. Select documents in the list, then press
**Generate graph** to draw the graph around them. **Export HTML** saves that graph as one file you can give to anyone: it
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
- Filter by reference counts with the **Out** and **In** sliders: drag either end, or type a number
  in the box at that end, to keep only documents making (Out) or receiving (In) between a minimum and
  a maximum number of references. For example, Out from 50 up to the maximum lists the documents making 50 or more
  references; In from 10 up to the maximum plus Out from 0 to 0 lists documents cited at least 10 times that cite
  nothing. A slider left at both ends filters nothing. The counts are for the whole database, as
  in the Out and In columns.
- Each row shows the status dot, ID, title, and how many references the document makes (**Out**)
  and receives (**In**).
- Tick documents to select them; **Clear** unticks them all. Ticks are kept while you search.
- **Select all (N)** selects every document matching the current search and filters, including
  the ones not loaded into the list yet. With no search or filter that is the whole database.

## Drawing options and Generate (bottom left)

| Option | Meaning |
|---|---|
| Steps out | How far to go from the ticked documents (0 to 3; default 1) |
| Follow | References both ways, only those **made**, or only those **received** |
| Labels | Which reference labels to follow |
| View | 2D or 3D |

Nothing is drawn until you press **Generate graph**. Ticking documents or changing an option does
not redraw: the count above the button ("1,240 documents selected") shows what will be drawn, and
"Changed since last generated" appears when the graph on screen no longer matches your choices.

**Abort generation** stops a graph that is still being generated, for example after selecting the
wrong documents or too many. Whatever was on screen before stays there.

The address bar keeps your selection (up to 200 documents), so a refresh or a bookmark restores
the same choices; press **Generate graph** to draw them.
If more than 5,000 documents are in reach, the nearest and most connected are kept and the title
block says how many were left out.

## The graph (right)

- **Documents**: solid dots, as in 3D: processed ones blue, referenced-only ones orange.
  Bigger means referenced more often; ticked documents are drawn larger still.
  No names are drawn on the graph, so large graphs stay readable.
  The document whose details are open has a dark ring.
- **References**: arrows from the citing document to the cited one, coloured by label.
- **Hover** a document to highlight its direct connections and show its ID and title. The hover target never gets smaller than a few pixels, so dots stay easy to
  point at when zoomed far out.
- **Click** a document for its details: title, author, dates, pages, file, and lists of
  **References** and **Referenced by** with label and pages. Click an ID in a list to jump to it.
  "N more not in this graph" counts references to documents outside the drawing.
- **Layers** (top left) is the legend and the filter: click a row to hide or show it.
  **Hide unconnected** hides documents left without a visible reference.
- **Find in this graph** searches the drawn documents by ID or title. **Fit to view** re-centres.
- The **title block** (bottom right) says what the graph is centred on, what is showing, and when and
  from which database it was made.

In 3D: left-drag rotates, the wheel zooms, right-drag pans. Documents with no references sit in a
loose ring just outside the rest of the graph.

## Export HTML

**Export HTML** downloads the graph on screen (the last one generated) as `simple-kg-2d-….html` or `simple-kg-3d-….html`.
It holds exactly what is drawn (the same documents and references, with your hidden layers left out)
and nothing else from the database. The file is fully interactive: zoom, rotate, click, search and
filter all work. A 2D file is about 0.3 MB plus the data; a 3D file about 1.6 MB plus the data.

From Python, `KnowledgeGraph.render_graph(out_path, start=[...], hops=1, direction="both",
labels=None, mode="2d")` writes the same kind of file.

## Very large collections

The viewer draws the neighbourhood of the documents you select. **Select all** works, but at most
5,000 documents are drawn and a graph that size is slow to settle. For a picture
of the whole collection, export GraphML (`simple-kg export -o graph.graphml`) and open it in Gephi.
