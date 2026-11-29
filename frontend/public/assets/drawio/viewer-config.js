// The draw.io viewer defaults to its hosted services unless these URLs are supplied.
(() => {
  const base = new URL('.', document.currentScript.src).href.replace(/\/$/, '');
  Object.assign(window, {
  DRAWIO_BASE_URL: base,
  DRAWIO_SERVER_URL: `${base}/`,
  PROXY_URL: `${base}/proxy-disabled`,
  STYLE_PATH: `${base}/styles`,
  SHAPES_PATH: `${base}/shapes`,
  STENCIL_PATH: `${base}/stencils`,
  GRAPH_IMAGE_PATH: `${base}/img`,
  DRAW_MATH_URL: `${base}/math-disabled`,
  mxBasePath: `${base}/mxgraph/`,
  mxImageBasePath: `${base}/mxgraph/images`,
  mxLanguage: 'en',
  mxLoadResources: false,
  });
})();
