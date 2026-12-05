# Vendored third-party libraries

These files are committed so that the interface works offline and loads nothing from external hosts.

| Library | Version | File(s) | Licence | Source |
|---|---|---|---|---|
| three.js | 0.170.0 (r170, published 2024-10-31) | `three/three.module.min.js` (ES module, 691,648 bytes), `three/LICENSE` | MIT | npm package `three@0.170.0` |
| Plotly.js, basic bundle | 2.35.2 (published 2024-09-10) | `plotly/plotly-basic.min.js` (UMD, sets `window.Plotly`, 1,071,091 bytes), `plotly/LICENSE` | MIT | npm package `plotly.js-basic-dist-min@2.35.2` |

**Integrity:**
- three.js npm tarball integrity, checked by `npm pack` against the registry: `sha512-FQK+LEpYc0fBD+J8g6oSEyyNzjp+Q7Ks1C568WWaoMRLW+TkNNWmenWeGgJjV105Gd+p/2ql1ZcjYvNiPZBhuQ==`
- `three/three.module.min.js` SHA-256: `08fd7545d13d2c7fb65ab691530a802dafefd638596501854f267d0fb13c39e7` (also checked by `tests/test_frontend_static.py`)
- Plotly npm tarball integrity: `sha512-+apJo+/k9YcDH7W39uIONM+t4P6x15w2MEZnmbi3JjGAl9yW1ZJmyqq4xtynwuIbyU26Nv+4oVu1IULGgUkzlQ==`
- `plotly/plotly-basic.min.js` SHA-256: `138c2e81014b979dc00867a93da55b7605a17495ee78dd7afb433b7f021dfcfa` (also checked by `tests/test_frontend_static.py`)

**Use:**
- three.js: the page maps the bare specifier `three` to `vendor/three/three.module.min.js` with an import map in `index.html`. Only the core module is used; no example add-ons are vendored.
- Plotly: loaded on demand by `scripts/charts.js`, the first time a graph is drawn. The basic bundle (scatter traces, error bars, log axes, filled bands, PNG export) is enough for this app, and it is about a quarter of the size of the full bundle.

**Update:** `npm pack <package>@<version>`, extract the file(s) listed above and `package/LICENSE`, then update this table and the checksum in the test.
