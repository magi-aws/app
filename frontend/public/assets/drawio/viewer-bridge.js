(() => {
const container = document.getElementById('diagram');
const origin = window.location.origin;
let viewer;
let highlight;

function highlightCell(id) {
  const cell = viewer?.graph.getModel().getCell(id);
  highlight?.highlight(cell && cell.vertex ? viewer.graph.view.getState(cell) : null);
}

function send(type, data = {}) {
  window.parent.postMessage({ type, ...data }, origin);
}

window.addEventListener('message', (event) => {
  if (event.origin !== origin || event.source !== window.parent || !event.data) return;
  const { type, xml, action } = event.data;
  if (type === 'magi.drawio.open' && typeof xml === 'string') {
    try {
      highlight?.destroy();
      if (viewer) viewer.graph.destroy();
      container.replaceChildren();
      const root = new DOMParser().parseFromString(xml, 'application/xml').documentElement;
      if (root.localName !== 'mxfile') throw new Error('Invalid Draw.io file');
      // viewer-static already bundles JavaScript shapes. Load the retained AWS stencil set only.
      mxStencilRegistry.filesLoaded[`${window.SHAPES_PATH}/mxAWS4.js`] = true;
      mxStencilRegistry.allowEval = false;
      viewer = new GraphViewer(container, root, {
        'auto-fit': true,
        'dark-mode': 'light',
        responsive: false,
        resize: false,
        center: true,
        border: 18,
        lightbox: false,
      });
      highlight = new mxCellHighlight(viewer.graph, '#4d8ee8', 2, false);
      viewer.graph.addMouseListener({
        mouseDown() {},
        mouseMove() {},
        mouseUp(_sender, mouse) {
          const cell = mouse.getCell();
          if (cell && cell.vertex && cell.id) {
            highlightCell(cell.id);
            send('magi.drawio.cell', { id: cell.id });
          }
        },
      });
      const bounds = viewer.graph.getGraphBounds();
      const scale = viewer.graph.view.scale || 1;
      send('magi.drawio.rendered', { width: bounds.width / scale, height: bounds.height / scale });
    } catch {
      send('magi.drawio.error');
    }
  } else if (type === 'magi.drawio.select' && viewer && typeof event.data.id === 'string') {
    highlightCell(event.data.id);
  } else if (type === 'magi.drawio.zoom' && viewer) {
    if (action === 'in') viewer.graph.zoomIn();
    if (action === 'out') viewer.graph.zoomOut();
    if (action === 'fit') viewer.fitGraph();
  }
});
window.addEventListener('resize', () => viewer?.fitGraph());
})();
