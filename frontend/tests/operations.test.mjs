import { openSettings } from './support/browser-fixture.mjs';
import assert from 'node:assert/strict';
import { mkdir } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';
import { after, before, test } from 'node:test';
import { startBrowserFixture } from './support/browser-fixture.mjs';

let fixture;
const output = fileURLToPath(new URL(`../../.iac-agent/ui-refresh/${new Date().toISOString().replace(/[:.]/g, '-')}/`, import.meta.url));
before(async () => { await mkdir(output, { recursive: true }); fixture = await startBrowserFixture(); });
after(async () => { await fixture?.close(); console.log(`UI previews: ${output}`); });

async function openAdmin(page, view = 'overview') {
  await page.goto(fixture.adminURL + '/#/' + view);
  await page.locator('.admin[data-connection="ready"]').waitFor();
}
const sections = (page) => page.getByRole('navigation', { name: 'Admin sections' });

async function noOverflow(page) {
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), page.viewportSize().width,
    JSON.stringify(await page.evaluate(() => [...document.querySelectorAll('main:not([hidden]) *')]
      .filter((element) => element.getBoundingClientRect().right > innerWidth + 1)
      .map((element) => ({ tag: element.tagName, class: element.className })).slice(0, 8))));
}

test('configured Langfuse shows real saved trace links and fits mobile without the disconnected banner', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 390, height: 844 } });
  const traceId = 'a'.repeat(32), conversationId = 'b'.repeat(32);
  try {
    await page.route('**/api/v1/operations', async route => {
      const response = await route.fetch();
      const data = await response.json();
      data.dashboards.langfuse = 'http://localhost:3000/project/magi-local';
      data.events = [{ conversation_id: conversationId, trace_id: traceId, at: '2026-12-02T12:00:00Z', action: 'advise', source: 'model', elapsed_ms: 123 }];
      await route.fulfill({ json: data });
    });
    await openAdmin(page);
    await sections(page).getByRole('button', { name: 'Traces', exact: true }).click();
    const region = page.getByRole('region', { name: 'Trace explorer' });
    await region.getByRole('heading', { name: 'Langfuse traces', exact: true }).waitFor();
    assert.equal(await region.getByRole('link', { name: 'Open Langfuse', exact: true }).getAttribute('href'), 'http://localhost:3000/project/magi-local');
    assert.equal(await region.locator('.trace-row').getAttribute('href'), 'http://localhost:3000/project/magi-local/traces/'+traceId);
    assert.equal(await page.getByText('Data source not connected', { exact: true }).count(), 0);
    await noOverflow(page);
    await page.setViewportSize({ width: 320, height: 700 });
    await noOverflow(page);
  } finally { await page.close(); }
});

test('LangSmith shows its dashboard and saved trace IDs without inventing provider trace links', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 390, height: 844 } });
  const traceId = 'c'.repeat(32);
  try {
    await page.route('**/api/v1/operations', async route => {
      const data = await (await route.fetch()).json();
      data.engine.report.tracing = { provider: 'langsmith', configured: true, coverage: 'agents-models-tools', delivery_verified: false };
      data.dashboards.tracing = 'https://smith.langchain.com';
      data.dashboards.langfuse = null;
      data.events = [{ conversation_id: 'd'.repeat(32), trace_id: traceId, at: '2026-12-03T12:00:00Z', action: 'generate', source: 'fixture', elapsed_ms: 123 }];
      await route.fulfill({ json: data });
    });
    await openAdmin(page);
    await sections(page).getByRole('button', { name: 'Connections', exact: true }).click();
    await page.getByRole('heading', { name: 'LangSmith', exact: true }).first().waitFor();
    await sections(page).getByRole('button', { name: 'Traces', exact: true }).click();
    const region = page.getByRole('region', { name: 'Trace explorer' });
    await region.getByRole('heading', { name: 'LangSmith traces', exact: true }).waitFor();
    assert.equal(await region.getByRole('link', { name: 'Open LangSmith', exact: true }).getAttribute('href'), 'https://smith.langchain.com');
    assert.equal(await region.locator('.trace-row').getAttribute('href'), null);
    await region.getByText(traceId, { exact: true }).waitFor();
    assert.equal(await region.locator('.trace-row small').evaluateAll(elements =>
      elements.some(element => element.scrollWidth > element.clientWidth)), false, 'Trace identifiers must fit their own column.');
    assert.equal(await page.getByText('Data source not connected', { exact: true }).count(), 0);
    await noOverflow(page);
  } finally { await page.close(); }
});

test('larger chat type is readable, and the admin app lists the activity without its content', { timeout: 60_000 }, async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 1000 }, reducedMotion: 'reduce' });
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  try {
    await page.goto(fixture.baseURL);
    await page.locator('.survey .delegate').click();
    let composer = page.getByRole('textbox', { name: 'Write a message' });
    await composer.fill('EC2 và ECS khác nhau thế nào?');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await page.getByText('giúp chạy ứng dụng đóng gói thành container', { exact: false }).waitFor();
    composer = page.getByRole('textbox', { name: 'Nhập tin nhắn' });
    await composer.fill('My unfinished message');
    assert.equal(await composer.evaluate(element => getComputedStyle(element).fontSize), '14px');
    assert.equal(await page.locator('.assistant-turn .message-body').evaluate(element => getComputedStyle(element).fontSize), '14px');
    assert.equal((await page.getByRole('button', { name: 'Gửi', exact: true }).boundingBox()).height, 32);
    await page.screenshot({ path: join(output, 'desktop-chat.png') });
    const admin = await fixture.browser.newPage();
    try {
      await admin.goto(fixture.adminURL + '/#/activity');
      await admin.getByRole('button', { name: 'AWS advice', exact: false }).first().click();
      await admin.locator('.activity-detail').waitFor();
      assert.equal(await admin.getByText('EC2 và ECS', { exact: false }).count(), 0);
    } finally { await admin.close(); }
    assert.equal(await composer.inputValue(), 'My unfinished message');
    await page.setViewportSize({ width: 390, height: 844 });
    await noOverflow(page);
    assert.equal(await page.locator('.result, .mobile-panels').count(), 0);
    await composer.fill('Create a private S3 bucket in Tokyo.');
    await composer.press('Enter');
    await page.getByRole('button', { name: /^(Create the code|Tạo code)$/ }).click();
    await page.locator('.result[data-status=SUCCEEDED]').waitFor({ state: 'attached' });
    await page.getByRole('navigation', { name: 'Main panels' }).getByRole('button', { name: 'Results', exact: true }).click();
    await noOverflow(page);
    await page.screenshot({ path: join(output, 'mobile-workspace.png') });
    assert.deepEqual(errors, []);
  } finally { await page.close(); }
});

test('live system checks refresh, expose dependency failures and mark stale results', { timeout: 60_000 }, async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 1000 }, reducedMotion: 'reduce' });
  try {
    await page.clock.install();
    await openAdmin(page);
    const panel = page.getByRole('region', { name: 'Live system status' });
    await panel.waitFor();
    assert.equal(await panel.locator('.system-check').count(), 7);
    assert.equal(await panel.locator('[data-system="backend"]').getAttribute('data-status'), 'up');
    assert.equal(await panel.locator('[data-system="engine"]').getAttribute('data-status'), 'up');
    let failure = false;
    await page.route('**/api/v1/status', async (route) => {
      if (failure) return route.fulfill({ status: 503, json: { error: { code: 'STATUS_UNAVAILABLE' } } });
      const response = await route.fetch();
      const health = await response.json();
      health.status = 'degraded';
      health.checks = health.checks.map((check) => check.id === 'engine' ? {
        ...check, status: 'down', detail: 'Engine connection failed.', error_code: 'ENGINE_UNAVAILABLE',
      } : check);
      await route.fulfill({ json: health });
    });
    await page.clock.runFor(30_000);
    await panel.getByRole('status').getByText('Needs attention', { exact: true }).waitFor();
    assert.equal(await panel.locator('[data-system="engine"]').getAttribute('data-status'), 'down');
    await panel.getByText('ENGINE_UNAVAILABLE', { exact: true }).waitFor();
    failure = true;
    await page.clock.runFor(30_000);
    await panel.getByRole('status').getByText('Status out of date', { exact: true }).waitFor();
    await page.getByRole('button', { name: 'Refresh status', exact: true }).click();
    await panel.getByRole('status').getByText('Systems responding', { exact: true }).waitFor();
    assert.equal(await panel.locator('[data-system="engine"]').getAttribute('data-status'), 'up');
    await page.route('**/api/v1/operations', (route) => route.fulfill({ status: 503, json: { error: { code: 'STATUS_UNAVAILABLE' } } }));
    await page.getByRole('button', { name: 'Refresh status', exact: true }).click();
    await panel.getByRole('status').getByText('Status out of date', { exact: true }).waitFor();
    failure = false;
    await page.clock.runFor(30_000);
    await panel.getByRole('status').getByText('Needs attention', { exact: true }).waitFor();
  } finally { await page.close(); }
});

test('system status recovers automatically when the initial backend request fails', { timeout: 60_000 }, async () => {
  const page = await fixture.browser.newPage({ reducedMotion: 'reduce' });
  try {
    await page.clock.install();
    let unavailable = true;
    await page.route('**/api/v1/operations', async (route) => {
      if (unavailable) return route.fulfill({ status: 503, json: { error: { code: 'STATUS_UNAVAILABLE' } } });
      await route.continue();
    });
    await page.goto(fixture.adminURL);
    await page.getByRole('alert').waitFor();
    unavailable = false;
    await page.clock.runFor(30_000);
    const panel = page.getByRole('region', { name: 'Live system status' });
    await panel.getByRole('status').getByText('Systems responding', { exact: true }).waitFor();
    assert.equal(await page.getByRole('alert').count(), 0);
  } finally { await page.close(); }
});

test('welcome and composer stay usable on desktop, phones and short viewports', { timeout: 60_000 }, async () => {
  for (const [width, height] of [[1440, 900], [1280, 720], [768, 1024], [390, 844], [320, 700], [844, 390], [390, 420]]) {
    const page = await fixture.browser.newPage({ viewport: { width, height }, reducedMotion: 'reduce' });
    try {
      await page.goto(fixture.baseURL);
      const welcome = page.getByRole('heading', { name: 'What do you want to build on AWS?', exact: true });
      await welcome.waitFor();
      const log = await page.getByRole('log', { name: 'Conversation' }).boundingBox();
      const heading = await welcome.boundingBox();
      assert.ok(log.height >= 80, `${width}×${height}: space to read messages`);
      assert.ok(heading.y >= log.y && heading.y + heading.height <= log.y + log.height,
        `${width}×${height}: welcome heading is visible without scrolling`);
      await page.locator('.survey .delegate').click();
      const composer = page.getByRole('textbox', { name: 'Write a message' });
      await composer.fill('My unfinished message');
      const send = await page.getByRole('button', { name: 'Send', exact: true }).boundingBox();
      assert.ok(send.y >= 0 && send.y + send.height <= height, `${width}×${height}: Send stays on screen`);
      assert.equal(send.height, width >= 1024 ? 32 : 44, `${width}×${height}: Send target`);
      await noOverflow(page);
      assert.equal(await page.locator('.result, .mobile-panels').count(), 0);
      await page.screenshot({ path: join(output, `${width}-${height}-welcome.png`) });
      if (width <= 850) {
        await composer.fill('Create a private S3 bucket in Tokyo.');
        await composer.press('Enter');
        await page.getByRole('button', { name: /^(Create the code|Tạo code)$/ }).click();
        await page.locator('.result[data-status=SUCCEEDED]').waitFor({ state: 'attached' });
        await composer.fill('My unfinished message');
        const panels = page.getByRole('navigation', { name: 'Main panels' });
        await panels.getByRole('button', { name: 'Results', exact: true }).click();
        const views = page.getByRole('navigation', { name: 'Workspace views' });
        for (const view of ['Source code', 'Checklist', 'Monthly cost', 'Architecture']) {
          await views.getByRole('button', { name: view, exact: true }).click();
          await noOverflow(page);
        }
        await panels.getByRole('button', { name: 'Conversation', exact: true }).click();
        assert.equal(await composer.inputValue(), 'My unfinished message');
      }
    } finally { await page.close(); }
  }
});

test('design previews support trace selection, metrics ranges, log filters and server-managed connection settings', { timeout: 60_000 }, async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 1560, height: 1150 }, reducedMotion: 'reduce' });
  const errors = [], external = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('request', (request) => {
    if (/^https?:/.test(request.url()) && new URL(request.url()).origin !== fixture.adminURL) external.push(request.url());
  });
  try {
    await openAdmin(page);
    const views = sections(page);
    await views.getByRole('button', { name: 'Traces', exact: true }).click();
    await page.getByRole('heading', { name: 'No trace source connected', exact: true }).waitFor();
    assert.equal(await page.locator('.trace-row').count(), 0);
    await page.getByRole('button', { name: 'Preview sample data', exact: true }).click();
    await page.getByText('Design preview · sample data', { exact: true }).waitFor();
    await page.getByLabel('Filter traces', { exact: true }).selectOption('Error');
    assert.equal(await page.locator('.trace-row').count(), 1);
    await page.locator('.trace-row').click();
    await page.getByRole('complementary', { name: 'Trace details' }).getByRole('heading', { name: 'Inspect a Terraform project', exact: true }).waitFor();
    await page.getByRole('navigation', { name: 'Trace detail views' }).getByRole('button', { name: 'Metadata', exact: true }).click();
    await page.locator('.metadata-fields').getByText('Design preview', { exact: true }).waitFor();
    await views.getByRole('button', { name: 'Metrics', exact: true }).click();
    await page.getByLabel('Metrics time range', { exact: true }).selectOption('24h');
    assert.equal(await page.getByRole('img', { name: /sample data/ }).count(), 2);
    await page.getByText('24 hours ago', { exact: true }).first().waitFor();
    await views.getByRole('button', { name: 'Logs', exact: true }).click();
    await page.getByLabel('Log level', { exact: true }).selectOption('ERROR');
    assert.equal(await page.locator('.log-row').count(), 1);
    await page.locator('.log-row').click();
    await page.locator('.log-context').getByText('SAMPLE_PARSE_ERROR', { exact: false }).waitFor();
    await views.getByRole('button', { name: 'Connections', exact: true }).click();
    await page.getByText('Server-managed settings', { exact: true }).waitFor();
    await page.getByText('Connection settings are managed by your workspace administrator.', { exact: false }).waitFor();
    assert.equal(await page.locator('.connection-form input').count(), 0);
    assert.deepEqual(errors, []);
    assert.deepEqual(external, []);
  } finally { await page.close(); }
});

for (const viewport of [{ width: 1440, height: 1000 }, { width: 768, height: 1024 }, { width: 390, height: 844 }, { width: 320, height: 700 }]) {
  test(`all admin layouts fit ${viewport.width}px`, { timeout: 60_000 }, async () => {
    const page = await fixture.browser.newPage({ viewport, reducedMotion: 'reduce' });
    try {
      await openAdmin(page);
      const views = sections(page);
      for (const view of ['Overview', 'Activity', 'Traces', 'Metrics', 'Logs', 'Connections']) {
        await views.getByRole('button', { name: view, exact: true }).click();
        if (view === 'Traces') await page.getByRole('button', { name: 'Preview sample data', exact: true }).click();
        await page.evaluate(() => document.fonts.ready);
        await noOverflow(page);
        await page.screenshot({ path: join(output, `${viewport.width}-${view.toLowerCase()}.png`) });
      }
    } finally { await page.close(); }
  });
}

test('empty filtered telemetry keeps its controls and clears stale trace details', async () => {
  const page = await fixture.browser.newPage();
  try {
    await page.goto(fixture.adminURL + '/#/traces');
    await page.getByRole('button', { name: 'View sample layout', exact: true }).click();
    const query = page.getByRole('textbox', { name: 'Search traces', exact: true });
    await query.fill('no-matching-trace');
    await page.getByText('No sample traces match this filter.', { exact: true }).waitFor();
    await page.getByRole('complementary', { name: 'Trace details' }).getByRole('heading', { name: 'Select a trace' }).waitFor();
    assert.equal(await query.inputValue(), 'no-matching-trace');
    await page.getByRole('button', { name: 'Clear filters', exact: true }).click();
    assert.equal(await page.locator('.trace-row').count(), 3);
    await sections(page).getByRole('button', { name: 'Logs', exact: true }).click();
    await page.getByRole('textbox', { name: 'Search logs', exact: true }).fill('nothing-matches');
    await page.getByText('No sample logs match this filter.', { exact: true }).waitFor();
    await page.getByRole('button', { name: 'Clear filters', exact: true }).click();
    assert.equal(await page.locator('.log-row').count(), 5);
  } finally { await page.close(); }
});

test('admin navigation supports keyboard activation, Back and reload', async () => {
  const page = await fixture.browser.newPage();
  try {
    await openAdmin(page);
    const metrics = sections(page).getByRole('button', { name: 'Metrics', exact: true });
    await metrics.press('Enter');
    await page.getByRole('heading', { name: 'Metrics', exact: true }).waitFor();
    assert.equal(new URL(page.url()).hash, '#/metrics');
    await sections(page).getByRole('button', { name: 'Overview', exact: true }).click();
    await page.goBack();
    await page.reload();
    await page.getByRole('heading', { name: 'Metrics', exact: true }).waitFor();
  } finally { await page.close(); }
});

test('desktop density leaves room for the diagram and inspector', async t => {
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
  t.after(() => page.close());
  await page.goto(fixture.baseURL);
  await page.locator('.survey .delegate').click();
  await page.locator('.chat-empty h2').waitFor();
  const style = (selector, property) => page.locator(selector).first().evaluate((element, key) => getComputedStyle(element)[key], property);
  const box = selector => page.locator(selector).first().boundingBox();
  assert.equal(await style('body', 'fontSize'), '14px');
  assert.equal(await style('.chat-empty h2', 'fontSize'), '20px');
  assert.equal(await style('.new-run', 'fontSize'), '13px');
  assert.equal(await style('.sidebar-label', 'fontSize'), '12px');
  assert.equal(await style('.new-run', 'borderRadius'), '8px');
  assert.equal((await box('.sidebar')).width, 224);
  assert.equal((await box('.topbar')).height, 44);
  for (const selector of ['.new-run', '.sidebar-search', '.starter-prompt', '.prompt-form textarea', '.send-button']) {
    assert.equal((await box(selector)).height, 32, selector);
  }
  assert.equal((await box('.send-button')).width, 32);
  await openSettings(page);
  assert.equal((await box('.preference button')).height, 32);
  await page.locator('.account-back').click();

  await page.locator('#message').fill('Create a private S3 bucket in Tokyo.');
  await page.locator('.send-button').click();
  await page.getByRole('button', { name: /^(Create the code|Tạo code)$/ }).click();
  const bucket = page.frameLocator('.drawio-frame').getByText('Amazon S3', { exact: true });
  await bucket.waitFor();
  await page.locator('.assistant-turn .message-body').first().waitFor();
  assert.equal(await style('.assistant-turn .message-body', 'lineHeight'), '21px');
  assert.ok((await box('.drawio-frame')).width >= 840);
  assert.equal(await style('.result', 'borderRadius'), '12px');
  await bucket.click();
  await page.locator('.resource-card[aria-current=true] .configure').click();
  await page.locator('.edit-fields .picker').first().waitFor();
  assert.equal(await style('.resource-inspector', 'padding'), '12px');
  assert.equal(await style('.edit-fields', 'gap'), '8px');
  assert.equal(await style('.edit-fields > div', 'gap'), '4px 8px');
  for (const selector of ['.result > .tabs button', '.canvas-tools .picker', '.edit-fields .picker', '.edit-fields input:not([type=checkbox])']) {
    assert.equal((await box(selector)).height, 32, selector);
  }
  await page.setViewportSize({ width: 1152, height: 768 });
  const tabs = await box('.resource-inspector > .tabs');
  assert.ok((await box('.edit-fields')).y >= tabs.y + tabs.height + 4);
});

test('a wide touch screen keeps 44px targets', async t => {
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 900 }, hasTouch: true });
  t.after(() => page.close());
  await page.goto(fixture.baseURL);
  await page.locator('.survey .delegate').click();
  await page.locator('.chat-empty h2').waitFor();
  assert.equal(await page.evaluate(() => matchMedia('(pointer: coarse)').matches), true);
  assert.equal(await page.locator('#message').evaluate(element => getComputedStyle(element).fontSize), '16px');
  for (const selector of ['.new-run', '.sidebar-search', '.starter-prompt', '[popovertarget=settings]', '.send-button']) {
    const { width, height } = await page.locator(selector).first().boundingBox();
    assert.ok(width >= 44 && height >= 44, selector);
  }
});
