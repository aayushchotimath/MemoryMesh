# Third-Party Notices

MemoryMesh is licensed under the Apache License, Version 2.0 (see `LICENSE`).
This file records the third-party software and attribution notices that apply
to the prototype.

## Graphify

- Project: Graphify — code knowledge graph tooling
- Source: https://github.com/Graphify-Labs/graphify
- Copyright: 2026 Safi Shamsi and the Graphify contributors
- Primary license: Apache License 2.0
- Legacy license: MIT for portions contributed before relicensing

Required notice, reproduced from Graphify's `NOTICE`:

```text
Graphify
Copyright 2026 Safi Shamsi and the Graphify contributors.

This product is licensed under the Apache License, Version 2.0 (see LICENSE).

Portions of this software were contributed under the MIT License prior to the
relicensing and remain available under those terms. The original MIT license
text is retained in LICENSE-MIT.
```

MemoryMesh implements a Graphify-compatible `graph.json` import/export format
and independently implements the temporal-memory design described in its own
foundation documents. No Graphify source files are vendored in this repository.
MemoryMesh is not affiliated with, sponsored by, or endorsed by Graphify Labs.
The Graphify name is used only for attribution and format interoperability.

The Apache-2.0 text is in `LICENSE`. The legacy MIT text is in `LICENSE-MIT`.

## Cytoscape.js

- Project: Cytoscape.js
- Source: https://github.com/cytoscape/cytoscape.js
- Copyright: (c) 2016-2024, The Cytoscape Consortium
- License: MIT

A minified local copy is bundled at `assets/cytoscape.min.js` so the graph view
works without a CDN or network connection. The full license text is retained at
`assets/CYTOSCAPE_LICENSE.txt`.

## Python dependencies

The prototype uses the following packages. Versions below are the ones used for
the recorded test run; each package remains under its own license.

| Package | Version used | License (from package metadata) |
|---|---|---|
| Streamlit | 1.68.0 | Apache-2.0 |
| NetworkX | 3.7 | BSD-3-Clause |
| Pydantic | 2.14.4 | MIT |
| RapidFuzz | 3.14.7 | MIT |
| python-dateutil | 4.0.0 | BSD-3-Clause |
| PyYAML | 6.0.4 | MIT |
| pytest | 9.2.0 | MIT |

Install-time dependencies of those packages may carry additional licenses.
Consult each installed package's metadata and license files for the complete
terms.

## Fonts and icons

The UI uses only system fonts and Unicode glyphs. No third-party font or icon
asset is bundled.
