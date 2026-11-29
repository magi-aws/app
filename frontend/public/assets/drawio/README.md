# Draw.io viewer assets

The viewer and default stylesheet come from [jgraph/drawio v32.7.7](https://github.com/jgraph/drawio/tree/v32.7.7/src/main/webapp). `aws4-stencils.js` retains the `aws4.xml` entry and upstream decoder from that release's `js/stencils.min.js`. The other stencil libraries are outside the MAGI-AWS export profile. See `LICENSE` for the upstream Apache 2.0 license.

`viewer.html`, `viewer-config.js`, `viewer-bridge.js`, and `viewer.css` belong to MAGI-AWS. They load the vendor assets locally and pass the export XML and selected cell IDs between the app and the viewer.
