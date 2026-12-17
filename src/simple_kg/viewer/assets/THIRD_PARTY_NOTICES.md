# src/simple_kg/viewer/assets/THIRD_PARTY_NOTICES.md

Browser libraries embedded in the graph viewer and in exported HTML files. Downloaded once from the
npm registry (tarball integrity checked against the registry's sha512); never fetched at run time.

| File | Package | Version | Licence | sha256 |
|---|---|---|---|---|
| force-graph.min.js | force-graph | 1.52.1 | MIT (LICENSE-force-graph.txt) | dd7ed6871d5d715c1bf3d06281a652c9c77e613f445f31a48778e6ec07f46173 |
| 3d-force-graph.min.js | 3d-force-graph | 1.81.0 | MIT (LICENSE-3d-force-graph.txt) | 3e0376d80761f15157840d08f7d2c76a2e4a2b5564f6b6bb8bb0770206d9e176 |

Packages bundled inside those files (all permissive; copyright remains with their authors):

| Package | Licence | Source |
|---|---|---|
| d3-drag | ISC | https://github.com/d3/d3-drag |
| d3-zoom | ISC | https://github.com/d3/d3-zoom |
| kapsule | MIT | https://github.com/vasturiano/kapsule |
| d3-array | ISC | https://github.com/d3/d3-array |
| d3-scale | ISC | https://github.com/d3/d3-scale |
| bezier-js | MIT | https://github.com/Pomax/bezierjs |
| lodash-es | MIT | https://github.com/lodash/lodash |
| accessor-fn | MIT | https://github.com/vasturiano/accessor-fn |
| d3-force-3d | MIT | https://github.com/vasturiano/d3-force-3d |
| d3-selection | ISC | https://github.com/d3/d3-selection |
| float-tooltip | MIT | https://github.com/vasturiano/float-tooltip |
| index-array-by | MIT | https://github.com/vasturiano/index-array-by |
| @tweenjs/tween.js | MIT | https://github.com/tweenjs/tween.js |
| d3-scale-chromatic | ISC | https://github.com/d3/d3-scale-chromatic |
| canvas-color-tracker | MIT | https://github.com/vasturiano/canvas-color-tracker |
| three | MIT | https://github.com/mrdoob/three.js |
| three-forcegraph | MIT | https://github.com/vasturiano/three-forcegraph |
| three-render-objects | MIT | https://github.com/vasturiano/three-render-objects |

To update: download the new tarballs from registry.npmjs.org, check their integrity, copy
`package/dist/*.min.js`, and update this table and tests/test_viewer.py.
