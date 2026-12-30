import assert from 'node:assert/strict';
import { readFile, mkdir } from 'node:fs/promises';
import { after, before, test } from 'node:test';
import { pick, pickPreference, startBrowserFixture } from './support/browser-fixture.mjs';

let fixture, run;
before(async () => {
  fixture = await startBrowserFixture();
  const response = await fetch(fixture.baseURL + '/api/v1/runs', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text: 'Tạo VPC ở Singapore, subnet private, EC2 t3.micro không inbound, không NAT, không public IP. Thêm S3 private.' }),
  });
  assert.ok(response.ok);
  run = await response.json();
  const deadline = Date.now() + 15_000;
  while (run.status !== 'SUCCEEDED' && Date.now() < deadline) {
    assert.notEqual(run.status, 'FAILED', JSON.stringify(run.error));
    assert.notEqual(run.status, 'WAITING_FOR_INPUT');
    await new Promise((resolve) => setTimeout(resolve, 25));
    run = await (await fetch(fixture.baseURL + '/api/v1/runs/' + run.run_id)).json();
  }
  assert.equal(run.status, 'SUCCEEDED');
});
after(async () => { await fixture?.close(); });

async function workspace() {
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 1000 } });
  page.setDefaultTimeout(15_000);
  await page.addInitScript((id) => window === window.top && localStorage.setItem('iac-studio.runs', JSON.stringify({
    active: id, runs: [{ id, prompt: 'Private compute and storage', status: 'SUCCEEDED' }],
  })), run.run_id);
  await page.goto(fixture.baseURL);
  await page.getByRole('button', { name: 'Fit', exact: true }).waitFor();
  await page.locator('.zoom-controls button:not(:disabled)').first().waitFor();
  return page;
}

async function download(page, format) {
  if (!await page.locator('#downloads').isVisible()) await page.locator('[popovertarget=downloads]').click();
  const done = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Download image ' + format.toUpperCase(), exact: true }).click();
  const result = await done;
  assert.equal(result.suggestedFilename(), `architecture.${format}`);
  return readFile(await result.path());
}

test('export real SVG/PNG, copy an image and recover from denied clipboard access', { timeout: 60_000 }, async () => {
  const page = await workspace();
  try {
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    const frame = page.frameLocator('.drawio-frame');
    assert.equal(await frame.getByText('Security group', { exact: true }).count(), 0);
    const svg = await download(page, 'svg');
    const svgText = svg.toString();
    assert.match(svgText, /<svg/);
    assert.match(svgText, /EC2/);
    assert.match(svgText, /Amazon S3/);
    assert.doesNotMatch(svgText, /Security group|Route table/);
    const png = await download(page, 'png');
    assert.equal(png.subarray(0, 8).toString('hex'), '89504e470d0a1a0a');
    assert.ok(png.readUInt32BE(16) > 300 && png.readUInt32BE(20) > 200);
    // Check actual colored pixels, not just the presence of a PNG header.
    const colored = await page.evaluate(async (data) => {
      const image = new Image(); image.src = 'data:image/png;base64,' + data; await image.decode();
      const canvas = document.createElement('canvas'); canvas.width = image.width; canvas.height = image.height;
      const context = canvas.getContext('2d'); context.drawImage(image, 0, 0);
      const pixels = context.getImageData(0, 0, image.width, image.height).data;
      let colored = 0;
      for (let i = 0; i < pixels.length; i += 4) if (Math.max(...pixels.slice(i, i + 3)) - Math.min(...pixels.slice(i, i + 3)) > 50) colored++;
      return colored;
    }, png.toString('base64'));
    assert.ok(colored > 1000, `Expected rendered AWS icons; got ${colored} colored pixels`);
    await page.getByRole('button', { name: 'Zoom in', exact: true }).click();
    const zoomed = await download(page, 'png');
    assert.equal(zoomed.readUInt32BE(16), png.readUInt32BE(16));
    assert.equal(zoomed.readUInt32BE(20), png.readUInt32BE(20));

    await page.context().grantPermissions(['clipboard-read', 'clipboard-write']);
    await page.getByRole('button', { name: 'Copy image', exact: true }).click();
    await page.getByText('Image copied.', { exact: true }).waitFor();
    assert.ok(await page.evaluate(async () => (await navigator.clipboard.read()).some((item) => item.types.includes('image/png'))));
    await page.evaluate(() => { navigator.clipboard.write = async () => { throw new Error('Denied'); }; });
    await page.getByRole('button', { name: 'Copy image', exact: true }).click();
    await page.getByText('Could not copy the image. Download PNG instead.', { exact: true }).waitFor();
    await download(page, 'png');
    if (!await page.locator('#downloads').isVisible()) await page.locator('[popovertarget=downloads]').click();
    const editable = page.waitForEvent('download');
    await page.getByRole('link', { name: 'Download .drawio', exact: true }).click();
    const xml = await readFile(await (await editable).path(), 'utf8');
    assert.match(xml, /aws_security_group.app/);
    assert.match(xml, /parent="aws_subnet.isolated_1"/);
    assert.deepEqual(errors, []);
  } finally { await page.close(); }
});

test('a preview that first loads in a hidden tab initializes when shown', { timeout: 30_000 }, async () => {
  const page = await workspace();
  try {
    // Use the navigation controls to create a fresh, initially delayed iframe.
    await page.getByRole('button', { name: 'Monthly cost', exact: true }).click();
    await page.reload();
    await page.getByRole('button', { name: /^Edit usage: aws_s3_bucket/ }).click();
    await page.getByLabel('Average S3 Standard storage GiB per bucket').waitFor();
    let release;
    const held = new Promise((resolve) => { release = resolve; });
    await page.route('**/assets/drawio/viewer.html', async (route) => { await held; await route.continue(); }, { times: 1 });
    await page.getByRole('button', { name: 'Architecture', exact: true }).click();
    await page.locator('.drawio-frame').waitFor({ state: 'attached' });
    await page.getByRole('button', { name: 'Monthly cost', exact: true }).click();
    const loaded = page.waitForResponse('**/assets/drawio/viewer-bridge.js');
    release();
    await loaded;
    await page.getByRole('button', { name: 'Architecture', exact: true }).click();
    await page.locator('.zoom-controls button:not(:disabled)').first().waitFor();
    await page.frameLocator('.drawio-frame').getByText('Amazon EC2', { exact: true }).waitFor();
    assert.equal(await page.getByText('The preview could not load.', { exact: false }).count(), 0);
  } finally { await page.close(); }
});

test('identity and readiness loading reserve the workspace geometry without showing private content', { timeout: 30_000 }, async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 1000 } });
  try {
    let releaseAuth, releaseReady;
    const auth = new Promise((resolve) => { releaseAuth = resolve; });
    const ready = new Promise((resolve) => { releaseReady = resolve; });
    await page.route('**/api/v1/auth/config', async (route) => { await auth; await route.continue(); });
    await page.route('**/api/v1/ready', async (route) => { await ready; await route.continue(); });
    await page.goto(fixture.baseURL);
    await page.locator('.workspace-loading-shell').waitFor();
    const bounds = await page.locator('.workspace-panels').boundingBox();
    assert.equal(await page.getByRole('textbox', { name: 'Write a message' }).count(), 0);
    releaseAuth();
    await page.locator('.workspace-loading-shell').waitFor({ state: 'hidden' });
    await page.locator('.workspace-loading').waitFor();
    const checking = await page.locator('.workspace-panels:visible').boundingBox();
    assert.equal(checking.x, bounds.x);
    assert.equal(checking.width, bounds.width);
    releaseReady();
    await page.getByRole('button', { name: "Skip, I'll type" }).click();
    await page.getByRole('textbox', { name: 'Write a message' }).waitFor();
    const loaded = await page.locator('.workspace-panels:visible').boundingBox();
    assert.equal(loaded.x, bounds.x);
    assert.equal(loaded.width, bounds.width);
    assert.ok(Math.abs(loaded.y - bounds.y) < 16);
  } finally { await page.close(); }
});

test('output tabs retain canvas, cost drafts and scroll; narrow bilingual layouts stay inside the viewport', { timeout: 60_000 }, async () => {
  const page = await workspace();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  try {
    const frame = page.frameLocator('.drawio-frame');
    await frame.locator('body').evaluate(() => { window.magiRetainedCanvas = true; });
    await pick(page.getByLabel('Select resource'), 'aws_security_group.app');
    await frame.getByText('Security group', { exact: true }).waitFor();
    assert.equal(await page.getByRole('button', { name: 'Details', exact: true }).getAttribute('aria-pressed'), 'true');
    await page.getByRole('complementary', { name: 'Resource details' }).getByText('No inbound rules configured.').waitFor();
    const panel = page.locator('.output-panel:visible');
    await panel.evaluate((element) => { element.scrollTop = 100; });
    const scroll = await panel.evaluate((element) => element.scrollTop);
    await page.getByRole('button', { name: 'Monthly cost', exact: true }).click();
    await page.getByRole('button', { name: /^Edit usage: aws_s3_bucket/ }).click();
    const storage = page.getByLabel('Average S3 Standard storage GiB per bucket');
    await storage.fill('876');
    await page.getByRole('button', { name: 'Architecture', exact: true }).click();
    assert.ok(await frame.locator('body').evaluate(() => window.magiRetainedCanvas));
    assert.equal(await page.locator('.output-panel:visible').evaluate((element) => element.scrollTop), scroll);
    await page.getByRole('button', { name: 'Monthly cost', exact: true }).click();
    assert.equal(await storage.inputValue(), '876');
    await page.getByRole('table', { name: /^Cost breakdown/ }).waitFor();
    await page.getByRole('region', { name: 'Cost breakdown', exact: true }).waitFor();
    await mkdir(new URL('../../.iac-agent/output-interactions/', import.meta.url), { recursive: true });
    for (const language of ['en', 'vi']) {
      await pickPreference(page.getByRole('group', { name: 'Appearance' }), language === 'en' ? 'light' : 'dark');
      await pickPreference(page.getByRole('group', { name: 'Interface language' }), language);
      for (const [width, height] of [[320, 700], [390, 844], [768, 1024], [1440, 1000]]) {
        await page.setViewportSize({ width, height });
        if (width < 851) await page.getByRole('navigation', { name: language === 'en' ? 'Main panels' : 'Các khung làm việc' })
          .getByRole('button', { name: language === 'en' ? 'Results' : 'Kết quả', exact: true }).click();
        const dimensions = await page.evaluate(() => ({ width: document.documentElement.scrollWidth, height: document.documentElement.scrollHeight,
          panels: [...document.querySelectorAll('.output-panel:not([hidden])')].map((element) => [element.scrollWidth, element.clientWidth]) }));
        assert.equal(dimensions.width, width);
        assert.equal(dimensions.height, height);
        for (const [scrollWidth, clientWidth] of dimensions.panels) assert.ok(scrollWidth <= clientWidth);
        if (width === 390 || width === 1440) await page.screenshot({ path: new URL(`../../.iac-agent/output-interactions/cost-${language}-${width}.png`, import.meta.url).pathname });
      }
    }
    assert.deepEqual(errors, []);
  } finally { await page.close(); }
});

test('switching output tabs keeps both columns and tab labels stationary at responsive breakpoints', { timeout: 60_000 }, async () => {
  const page = await workspace();
  try {
    await page.evaluate(() => {
      window.tabFrames = [];
      document.querySelector('.tabs').addEventListener('click', () => {
        let remaining = 5;
        function sample() {
          const rect = (element) => { const { x, y, width, height } = element.getBoundingClientRect(); return [x, y, width, height]; };
          window.tabFrames.push({
            boxes: ['.assistant', '.result', '.tabs', '.workspace-view'].map((selector) => rect(document.querySelector(selector))),
            labels: [...document.querySelectorAll('.tabs button')].map((button) => button.getBoundingClientRect().width),
          });
          if (--remaining) requestAnimationFrame(sample);
        }
        sample();
      }, true);
    });
    for (const language of ['en', 'vi']) {
      await pickPreference(page.getByRole('group', { name: 'Interface language' }), language);
      for (const width of [1440, 1251, 1250, 1051, 1050, 851, 850, 390, 320]) {
        await page.setViewportSize({ width, height: width < 851 ? 844 : 900 });
        if (width < 851) await page.locator('.mobile-panels button').nth(1).click();
        await page.evaluate(() => { window.tabFrames = []; });
        for (const index of [0, 1, 2, 3, 0, 1, 0]) {
          await page.locator('.tabs button').nth(index).click();
          await page.evaluate(() => new Promise((resolve) => {
            let frames = 6;
            function tick() { if (--frames) requestAnimationFrame(tick); else resolve(); }
            requestAnimationFrame(tick);
          }));
        }
        const frames = await page.evaluate(() => window.tabFrames);
        const range = (values) => Math.max(...values) - Math.min(...values);
        for (let box = 0; box < frames[0].boxes.length; box++) for (let axis = 0; axis < 4; axis++) {
          assert.ok(range(frames.map((frame) => frame.boxes[box][axis])) <= 1,
            `${language}/${width}px: container ${box}, axis ${axis} moves when changing tabs`);
        }
        for (let label = 0; label < 4; label++) assert.ok(range(frames.map((frame) => frame.labels[label])) <= 1,
          `${language}/${width}px: label ${label} changes width when selected`);
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
      }
    }
  } finally { await page.close(); }
});

test('returning to Architecture preserves the actual diagram zoom', { timeout: 30_000 }, async () => {
  const page = await workspace();
  try {
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 });
      if (width < 851) await page.locator('.mobile-panels button').nth(1).click();
      await page.getByRole('button', { name: 'Architecture', exact: true }).click();
      await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      await page.getByRole('button', { name: 'Fit', exact: true }).click();
      await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      const label = page.frameLocator('.drawio-frame').getByText('Amazon EC2', { exact: true });
      const viewport = await page.frameLocator('.drawio-frame').locator('#diagram').evaluate((element) => ({
        width: element.clientWidth, available: innerWidth,
      }));
      assert.equal(viewport.width, viewport.available, `${width}px: diagram container retains its desktop width`);
      const canvas = await page.locator('.drawio-frame').boundingBox();
      for (const name of ['Amazon EC2', 'Amazon S3']) {
        const resource = await page.frameLocator('.drawio-frame').getByText(name, { exact: true }).boundingBox();
        assert.ok(resource.x >= canvas.x && resource.x + resource.width <= canvas.x + canvas.width,
          `${width}px: ${name} is clipped after Fit`);
      }
      const fitted = await label.boundingBox();
      for (let step = 0; step < 4; step++) await page.getByRole('button', { name: 'Zoom in', exact: true }).click();
      await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      const zoomed = await label.boundingBox();
      assert.ok(zoomed.width > fitted.width + 2, `${width}px: zoom must change rendered width: ${fitted.width} → ${zoomed.width}`);
      await page.getByRole('button', { name: 'Source code', exact: true }).click();
      await page.getByRole('button', { name: 'Architecture', exact: true }).click();
      // Include the resize animation frame that follows making the iframe visible.
      await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      const returned = await label.boundingBox();
      assert.ok(Math.abs(returned.width - zoomed.width) <= 1, `${width}px: returning to the diagram resets zoom`);
      await page.getByRole('button', { name: 'Fit', exact: true }).click();
      await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      const reset = await label.boundingBox();
      assert.ok(Math.abs(reset.width - fitted.width) <= 1, 'Fit must restore the original diagram scale');
    }
  } finally { await page.close(); }
});

test('selected resource and its configuration stay visible together without changing zoom', async () => {
  const page = await workspace();
  try {
    const frame = page.frameLocator('.drawio-frame');
    const label = frame.getByText('Amazon EC2', { exact: true });
    for (const width of [1152, 1440, 820, 390]) {
      await page.setViewportSize({ width, height: 900 });
      if (width <= 850) await page.locator('.mobile-panels button').nth(1).click();
      await page.getByRole('button', { name: 'Fit', exact: true }).click();
      await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      const fitted = await label.boundingBox();
      await label.click();
      const value = frame.locator('.node-value');
      await value.waitFor();
      assert.equal(await value.textContent(), await page.locator('.resource-card[aria-current=true] [data-setting=instance_type] dd').textContent());
      const selected = await label.boundingBox();
      const canvas = await page.locator('.drawio-frame').boundingBox();
      const panel = await page.locator('.resource-inspector').boundingBox();
      assert.ok(Math.abs(selected.width - fitted.width) <= 1);
      assert.ok(selected.x >= canvas.x && selected.x + selected.width <= canvas.x + canvas.width);
      assert.ok(selected.y >= canvas.y && selected.y + selected.height <= canvas.y + canvas.height);
      assert.ok(width > 850 ? panel.x >= canvas.x + canvas.width - 1 : panel.y >= canvas.y + canvas.height - 1);
      assert.ok(panel.y + panel.height <= 901);
      await page.getByRole("button", { name: "Fit", exact: true }).click();
      await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      await page.locator(".canvas-crop").waitFor({ state: "hidden" });
      for (const name of ["Amazon EC2", "Amazon S3"]) {
        const box = await frame.getByText(name, { exact: true }).boundingBox();
        const viewport = await page.locator(".drawio-frame").boundingBox();
        assert.ok(box.x >= viewport.x && box.x + box.width <= viewport.x + viewport.width, JSON.stringify({ width, name, box, viewport }));
        assert.ok(box.y >= viewport.y && box.y + box.height <= viewport.y + viewport.height);
      }
      await page.getByLabel('Close resource details').click();
      await value.waitFor({ state: 'hidden' });
    }
  } finally { await page.close(); }
});
