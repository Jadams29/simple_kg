<!-- docs/guide/viewer.md -->
# Graph viewer

!!! note "Planned"
    This feature is designed but not implemented yet. See the [plan](../plan.md) for status.

`simple-kg serve` opens the viewer in your browser: pick documents from the list, draw them, and use
**Export HTML** to save what is on screen as one 2D or 3D file that works offline.

- **2D** (force-graph) or **3D** (3d-force-graph).
- **Colours**: ingested documents vs referenced-only documents; edges coloured by label; legend.
- **Click a node**: title, author, dates, path; *Referenced in* grouped by source document with pages;
  outgoing references with pages.
- **Filters**: labels, status, ID search, minimum degree, focus on a node + N hops, hide isolated nodes.
- **Scope**: large collections are rendered around chosen start documents with a node cap. For a
  whole-collection overview export GraphML and open it in Gephi.
