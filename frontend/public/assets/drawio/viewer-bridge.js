(() => {
const container = document.getElementById('diagram');
const origin = window.location.origin;
let viewer;
let highlight;
let drafts = [];
let selectedId = '';
let lineId = '';
let cloudHeight;
let access = {};
let manualZoom = false;

let pendingXml;
let viewportWidth = 0;
let viewportHeight = 0;

function fitDiagram() {
  const graph = viewer.graph;
  graph.maxFitScale = 1.35;
  try {
    graph.fit();
    viewer.centerGraph(true, true);
    graph.container.scrollTo(0, 0);
    graph.initialViewState = { translate: graph.view.translate.clone(), scale: graph.view.scale };
  } finally { graph.maxFitScale = null; }
}

function detailCells() {
  const configuration = (cell) => /^aws_(?:route_table|security_group)\./.test(cell?.id || '');
  return Object.values(viewer.graph.getModel().cells).filter((cell) =>
    /(?:^|;)magiDetail=1(?:;|$)/.test(cell.style || '') || configuration(cell)
      || cell.edge && (configuration(cell.source) || configuration(cell.target)));
}

function setDetails(visible) {
  const model = viewer.graph.getModel();
  const layer = model.getCell('details');
  model.beginUpdate();
  try {
    if (layer) model.setVisible(layer, visible);
    else for (const cell of detailCells()) model.setVisible(cell, visible);
    // The row below the Region only holds detail icons. Close the gap while they are hidden.
    const cloud = model.getCell('cloud'), region = model.getCell('region');
    const roles = Object.values(model.cells).some(cell => cell.vertex && cell.parent === cloud && /^aws_iam_/.test(cell.id));
    if (cloud?.geometry && region?.geometry && layer && !roles && region.parent === cloud) {
      cloudHeight ??= cloud.geometry.height;
      const size = cloud.geometry.clone();
      size.height = visible ? cloudHeight : region.geometry.y + region.geometry.height + 12;
      model.setGeometry(cloud, size);
    }
  }
  finally { model.endUpdate(); }
  if (!manualZoom) fitDiagram();
}

async function exportImage(format) {
  // Draw.io exports the model, independent of preview zoom and selection highlights.
  const svg = viewer.graph.getSvg('#ffffff', 1, 16);
  const source = new XMLSerializer().serializeToString(svg);
  if (format === 'svg') return new Blob([source], { type: 'image/svg+xml' });
  const width = parseFloat(svg.getAttribute('width'));
  const height = parseFloat(svg.getAttribute('height'));
  if (!(width > 0 && height > 0)) throw new Error('Invalid image dimensions');
  const scale = Math.min(2, 4096 / Math.max(width, height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.ceil(width * scale));
  canvas.height = Math.max(1, Math.ceil(height * scale));
  const context = canvas.getContext('2d');
  if (!context) throw new Error('Canvas unavailable');
  const url = URL.createObjectURL(new Blob([source], { type: 'image/svg+xml' }));
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
    return await new Promise((resolve, reject) => canvas.toBlob(
      (blob) => blob ? resolve(blob) : reject(new Error('PNG export failed')), 'image/png'));
  } finally { URL.revokeObjectURL(url); }
}

// Keep inspector data outside the graph model and all exported images.
const valueLabel = document.createElement('span');
valueLabel.className = 'node-value';
document.body.append(valueLabel);
const roleCard = document.createElement('div');
roleCard.className = 'role-card';
roleCard.setAttribute('role', 'status');
document.body.append(roleCard);
function positionRole() {
  const state = viewer?.graph.view.getState(viewer.graph.getModel().getCell(lineId));
  roleCard.hidden = !state || !access[lineId];
  if (roleCard.hidden) return;
  // Sit on the middle of the longest stretch, inside the frame.
  const points = state.absolutePoints, box = container.getBoundingClientRect();
  let best = 0;
  const length = i => Math.hypot(points[i + 1].x - points[i].x, points[i + 1].y - points[i].y);
  for (let i = 1; i < points.length - 1; i++) if (length(i) > length(best)) best = i;
  const x = (points[best].x + points[best + 1].x) / 2 - container.scrollLeft + box.left;
  const y = (points[best].y + points[best + 1].y) / 2 - container.scrollTop + box.top;
  const { offsetWidth: w, offsetHeight: h } = roleCard;
  // Beside an upright stretch, above a level one, so the line itself stays in view.
  const upright = Math.abs(points[best].x - points[best + 1].x) < 2;
  const left = !upright ? x - w / 2 : x + w + 20 < innerWidth ? x + 12 : x - w - 12;
  const top = upright ? y - h / 2 : y - h < 18 ? y + 10 : y - h - 10;
  roleCard.style.left = Math.max(8, Math.min(left, innerWidth - w - 8)) + 'px';
  roleCard.style.top = Math.max(8, Math.min(top, innerHeight - h - 8)) + 'px';
}

// Lines can share a stretch. Clicking there again moves on to the next one.
function lineAt(event, first) {
  const box = container.getBoundingClientRect(), graph = viewer.graph;
  const x = event.clientX - box.left + container.scrollLeft, y = event.clientY - box.top + container.scrollTop;
  const near = Object.values(graph.getModel().cells).filter(cell => cell.edge && graph.isCellVisible(cell)
    && graph.view.getState(cell)?.absolutePoints?.some((p, i, all) => i && p && all[i - 1]
      && mxUtils.ptSegDistSq(all[i - 1].x, all[i - 1].y, p.x, p.y, x, y) <= 64)).map(cell => cell.id);
  return near.includes(lineId) ? near[(near.indexOf(lineId) + 1) % near.length] : first;
}

// One line at a time: light it up with both ends and show the role that allows it.
function highlightLine(id) {
  const graph = viewer.graph, cell = graph.getModel().getCell(id);
  if (!cell?.edge) return;
  lineId = id;
  const ends = [cell.source?.id, cell.target?.id];
  for (const item of Object.values(graph.getModel().cells)) {
    if (!item.vertex || !item.id.startsWith('aws_') || ends.includes(item.id)) continue;
    const state = graph.view.getState(item);
    for (const shape of [state?.shape, state?.text]) shape?.node.classList.add('dimmed');
  }
  highlight.highlight(graph.view.getState(cell));
  roleCard.replaceChildren();
  const { title, actions = [] } = access[id] ?? {};
  if (title) {
    if (actions.length) {
      const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      svg.setAttribute('viewBox', '0 0 60 60');
      for (const d of iconPaths().role ?? []) {
        const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
        path.setAttribute('d', d);
        svg.append(path);
      }
      roleCard.append(svg);
    }
    const text = document.createElement('div'), name = document.createElement('strong');
    name.textContent = title;
    text.append(name, ...actions.map(action => Object.assign(document.createElement('code'), { textContent: action })));
    roleCard.append(text);
  }
  positionRole();
}

function positionValue() {
  positionRole();
  for (const {id, marker} of drafts) {
    const box = viewer?.graph.view.getState(viewer.graph.getModel().getCell(id))?.shape?.node?.getBoundingClientRect();
    marker.hidden = !box;
    if (box) { marker.style.left = box.right + "px"; marker.style.top = box.top + "px"; }
  }
  const bounds = viewer?.graph.getGraphBounds();
  if (bounds) {
    const cropped = bounds.width > container.clientWidth || bounds.height > container.clientHeight;
    send('magi.drawio.crop', { cropped });
  }
  valueLabel.hidden = true;
  if (!selectedId || !valueLabel.textContent) return;
  const graph = viewer.graph;
  const state = graph.view.getState(graph.getModel().getCell(selectedId));
  const box = state?.text?.node?.getBoundingClientRect();
  if (!box?.width) return;
  valueLabel.style.left = (box.left + box.width / 2) + 'px';
  valueLabel.style.top = box.bottom + 'px';
  valueLabel.hidden = false;
}
container.addEventListener('scroll', positionValue, true);

// Share the local AWS stencil paths with the inspector without modifying the export model.
function iconPaths() {
  const icons = {};
  for (const name of ['s3', 'ec2', 'cloudfront', 'dynamodb', 'group_region', 'group_vpc2', 'group_security_group',
    'security_group', 'role', 'policy', 'internet_gateway', 'nat_gateway', 'elastic_ip_address', 'router']) {
    const stencil = mxStencilRegistry.getStencil('mxgraph.aws4.' + name);
    if (!stencil) continue;
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    const canvas = new mxSvgCanvas2D(svg);
    canvas.setFillColor('#ffffff');
    stencil.drawShape(canvas, { style: {} }, 0, 0, 60, 60);
    icons[name] = Array.from(svg.querySelectorAll('path'), path => path.getAttribute('d'));
  }
  return icons;
}

function highlightCell(id) {
  lineId = '';
  if (id !== selectedId) valueLabel.textContent = '';
  const cell = viewer?.graph.getModel().getCell(id);
  selectedId = cell?.vertex ? id : '';
  const graph = viewer.graph;
  for (const item of Object.values(graph.getModel().cells)) {
    if (!item.vertex || !item.id.startsWith('aws_')) continue;
    const state = graph.view.getState(item);
    for (const shape of [state?.shape, state?.text]) {
      shape?.node.classList.toggle('dimmed', !!selectedId && item.id !== selectedId);
    }
  }
  const bounds = viewer.graph.getGraphBounds();
  if (selectedId && (bounds.width > container.clientWidth || bounds.height > container.clientHeight)) {
    viewer.graph.scrollCellToVisible(cell, true);
  }
  positionValue();
  highlight?.highlight(cell && cell.vertex ? viewer.graph.view.getState(cell) : null);
}

function send(type, data = {}) {
  window.parent.postMessage({ type, ...data }, origin);
}

function openDiagram(xml) {
  if (!container.clientWidth || !container.clientHeight) { pendingXml = xml; return; }
  pendingXml = undefined;
  try {
    highlight?.destroy();
    if (viewer) viewer.graph.destroy();
    container.replaceChildren();
    const root = new DOMParser().parseFromString(xml, 'application/xml').documentElement;
    if (root.localName !== 'mxfile' || root.querySelector('script, foreignObject, iframe, a, image')
        || [...root.querySelectorAll('*')].some(node => [...node.attributes].some(attr =>
          /^(on|link|href|src)/i.test(attr.name) || /(?:https?:|javascript:|data:|<script|<svg|<img|image=)/i.test(attr.value)))) throw new Error('Invalid Draw.io file');
    // viewer-static already bundles JavaScript shapes. Load the retained AWS stencil set only.
    mxStencilRegistry.filesLoaded[`${window.SHAPES_PATH}/mxAWS4.js`] = true;
    mxStencilRegistry.allowEval = false;
    // The bridge owns resizing. Draw.io's observer also fits on tab visibility
    // changes, which would overwrite the saved zoom even at the same size.
    GraphViewer.useResizeSensor = false;
    // Draw.io checks inline dimensions, not computed CSS. Without these it
    // writes a fixed pixel width that survives shrinking to a phone viewport.
    container.style.width = '100%';
    container.style.height = '100%';
    viewer = new GraphViewer(container, root, {
      'auto-fit': true,
      'dark-mode': 'light',
      responsive: false,
      resize: false,
      center: true,
      border: 18,
      lightbox: false,
    });
    selectedId = lineId = '';
    roleCard.hidden = true;
    valueLabel.textContent = '';
    manualZoom = false;
    cloudHeight = undefined;
    setDetails(false);
    for (const cell of Object.values(viewer.graph.getModel().cells)) {
      const element = viewer.graph.view.getState(cell)?.shape?.node;
      if (!element || !cell.tooltip) continue;
      element.setAttribute('aria-label', cell.tooltip);
      if (cell.value === cell.tooltip) continue;
      const title = document.createElementNS('http://www.w3.org/2000/svg', 'title');
      title.textContent = cell.tooltip;
      element.append(title);
    }
    viewer.graph.setTolerance(8);  // Thin lines need a wider target.
    highlight = new mxCellHighlight(viewer.graph, '#4d8ee8', 2, false);
    let lastClick;
    viewer.graph.addMouseListener({
      mouseDown() {},
      mouseMove(_sender, mouse) {
        container.style.cursor = mouse.getCell()?.vertex || mouse.getCell()?.edge ? 'pointer' : '';
      },
      mouseUp(_sender, mouse) {
        const event = mouse.getEvent();
        // Opening the dock may move the cell between the two clicks.
        const double = lastClick && event.timeStamp - lastClick.time < 400 &&
          Math.hypot(event.screenX - lastClick.x, event.screenY - lastClick.y) < 5;
        // The gateway straddles the VPC border. Its transparent centre can hit the frame.
        const gateway = Object.values(viewer.graph.getModel().cells).find(cell => {
          if (!cell.id.startsWith('aws_internet_gateway.')) return false;
          const box = viewer.graph.view.getState(cell)?.shape?.node?.getBoundingClientRect();
          return box && event.clientX >= box.left && event.clientX <= box.right &&
            event.clientY >= box.top && event.clientY <= box.bottom;
        });
        const cell = gateway ?? mouse.getCell();
        const id = double ? lastClick.id : cell?.vertex ? cell.id : '';
        lastClick = double ? null : { id, time: event.timeStamp, x: event.screenX, y: event.screenY };
        const line = cell?.edge ? lineAt(event, cell.id) : '';
        highlightCell(id);
        if (line) highlightLine(line);
        send('magi.drawio.cell', { id, double: !!double });
      },
    });
    const bounds = viewer.graph.getGraphBounds();
    const scale = viewer.graph.view.scale || 1;
    viewportWidth = container.clientWidth;
    viewportHeight = container.clientHeight;
    send('magi.drawio.rendered', { icons: iconPaths(), width: bounds.width / scale, height: bounds.height / scale });
  } catch {
    send('magi.drawio.error');
  }
}

window.addEventListener('keydown', event => {
  if (event.key !== 'Escape') return;
  if (viewer) highlightCell('');
  send('magi.drawio.cell', { id: '' });
});
window.addEventListener('message', async (event) => {
  if (event.origin !== origin || event.source !== window.parent || !event.data) return;
  const { type, xml, action } = event.data;
  if (type === 'magi.drawio.palette') {
    document.documentElement.dataset.theme = event.data.theme;
    for (const [key, value] of Object.entries(event.data.colors)) document.documentElement.style.setProperty(key, value);
  } else if (type === 'magi.drawio.open' && typeof xml === 'string') {
    openDiagram(xml);
  } else if (type === 'magi.drawio.access') {
    access = event.data.lines;
  } else if (type === 'magi.drawio.draft' && Array.isArray(event.data.ids)) {
    drafts.forEach(item => item.marker.remove());
    drafts = [...new Set(event.data.ids)].map(id => {
      const marker = document.createElement('span');
      marker.className = 'node-value';
      marker.textContent = '●';
      marker.title = event.data.label;
      document.body.append(marker);
      return { id, marker };
    });
    positionValue();
  } else if (type === 'magi.drawio.select' && viewer && typeof event.data.id === 'string') {
    if (!event.data.id && lineId) return;  // Clearing the resource must not clear the line just clicked.
    const cell = viewer.graph.getModel().getCell(event.data.id);
    if (cell && !viewer.graph.isCellVisible(cell) || cell?.parent?.id === 'details' && !cell.parent.visible) {
      setDetails(true);
      send('magi.drawio.details', { visible: true });
    }
    highlightCell(event.data.id);
  } else if (type === 'magi.drawio.value' && event.data.id === selectedId && typeof event.data.value === 'string') {
    valueLabel.textContent = event.data.value;
    positionValue();
  } else if (type === 'magi.drawio.details' && viewer) {
    setDetails(event.data.visible === true);
    highlightCell(event.data.id);
  } else if (type === 'magi.drawio.export' && viewer && ['png', 'svg'].includes(event.data.format)
      && typeof event.data.requestId === 'string') {
    try {
      const blob = await exportImage(event.data.format);
      send('magi.drawio.exported', { requestId: event.data.requestId, blob });
    } catch {
      send('magi.drawio.exported', { requestId: event.data.requestId, error: true });
    }
  } else if (type === 'magi.drawio.zoom' && viewer) {
    manualZoom = action !== 'fit';
    if (action === 'in') viewer.graph.zoomIn();
    if (action === 'out') viewer.graph.zoomOut();
    if (action === 'fit') fitDiagram();
    positionValue();
  }
});
let resize;
function resizeDiagram() {
  cancelAnimationFrame(resize);
  resize = requestAnimationFrame(() => {
    const width = container.clientWidth;
    const height = container.clientHeight;
    if (width && height) {
      if (pendingXml) openDiagram(pendingXml);
      else if (viewer && (width !== viewportWidth || height !== viewportHeight)) {
        // Hiding/showing a tab emits resize events too. Only a real change in
        // available space should reset the user's zoom to fit the diagram.
        viewportWidth = width;
        viewportHeight = height;
        if (manualZoom || selectedId) {
          const line = lineId;
          viewer.centerGraph(true, true);
          highlightCell(selectedId);
          if (line) highlightLine(line);
        } else { fitDiagram(); positionRole(); }
      }
    }
  });
}
window.addEventListener('resize', resizeDiagram);
new ResizeObserver(resizeDiagram).observe(container);
})();
