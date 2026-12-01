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

async function openOperations(page) {
  const button = page.getByRole('button', { name: 'Observability', exact: true });
  if (!await button.isVisible()) await page.getByRole('button', { name: 'Open navigation', exact: true }).click();
  await button.click();
  await page.getByRole('heading', { name: 'Your observability stack', exact: true }).waitFor();
}

async function noOverflow(page) {
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), page.viewportSize().width,
    JSON.stringify(await page.evaluate(() => [...document.querySelectorAll('main:not([hidden]) *')]
      .filter((element) => element.getBoundingClientRect().right > innerWidth + 1)
      .map((element) => ({ tag: element.tagName, class: element.className })).slice(0, 8))));
}

test('larger chat type, navigation and activity preserve the conversation draft', { timeout: 60_000 }, async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 1000 }, reducedMotion: 'reduce' });
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  try {
    await page.goto(fixture.baseURL);
    const composer = page.getByRole('textbox', { name: 'Message MAGI-AWS' });
    await composer.fill('EC2 và ECS khác nhau thế nào?');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await page.getByText('ECS điều phối ứng dụng container', { exact: false }).waitFor();
    await composer.fill('My unfinished message');
    assert.ok(await composer.evaluate((element) => parseFloat(getComputedStyle(element).fontSize)) >= 16);
    assert.ok(await page.locator('.assistant-turn .message-body').evaluate((element) => parseFloat(getComputedStyle(element).fontSize)) >= 16);
    assert.ok((await page.getByRole('button', { name: 'Send', exact: true }).boundingBox()).height >= 44);
    await page.screenshot({ path: join(output, 'desktop-chat.png') });
    await openOperations(page);
    await page.getByRole('button', { name: 'AWS advice', exact: false }).click();
    await page.getByRole('button', { name: 'Open conversation', exact: false }).click();
    assert.equal(await composer.inputValue(), 'My unfinished message');
    await page.setViewportSize({ width: 390, height: 844 });
    await noOverflow(page);
    await page.getByRole('navigation', { name: 'Main panels' }).getByRole('button', { name: 'Workspace', exact: true }).click();
    await noOverflow(page);
    await page.screenshot({ path: join(output, 'mobile-workspace.png') });
    assert.deepEqual(errors, []);
  } finally { await page.close(); }
});

test('design previews support trace selection, metrics ranges, log filters and unsaved connection drafts', { timeout: 60_000 }, async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 1560, height: 1150 }, reducedMotion: 'reduce' });
  const errors = [], external = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('request', (request) => {
    if (/^https?:/.test(request.url()) && new URL(request.url()).origin !== fixture.baseURL) external.push(request.url());
  });
  try {
    await page.goto(fixture.baseURL);
    await openOperations(page);
    const views = page.getByRole('navigation', { name: 'Observability views' });
    await views.getByRole('button', { name: 'Traces', exact: true }).click();
    await page.getByRole('heading', { name: 'Your traces will live here.', exact: true }).waitFor();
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
    const url = page.locator('.connection-form').first().getByLabel('Dashboard URL', { exact: true });
    await url.fill('https://preview.example.com/');
    await page.locator('.connection-form').first().getByRole('button', { name: 'Clear draft', exact: true }).click();
    assert.equal(await url.inputValue(), '');
    await page.getByText('These forms preview the connection settings.', { exact: false }).waitFor();
    assert.deepEqual(errors, []);
    assert.deepEqual(external, []);
  } finally { await page.close(); }
});

for (const viewport of [{ width: 1440, height: 1000 }, { width: 768, height: 1024 }, { width: 390, height: 844 }, { width: 320, height: 700 }]) {
  test(`all observability layouts fit ${viewport.width}px`, { timeout: 60_000 }, async () => {
    const page = await fixture.browser.newPage({ viewport, reducedMotion: 'reduce' });
    try {
      await page.goto(fixture.baseURL);
      await openOperations(page);
      const views = page.getByRole('navigation', { name: 'Observability views' });
      for (const view of ['Overview', 'Traces', 'Metrics', 'Logs', 'Connections']) {
        await views.getByRole('button', { name: view, exact: true }).click();
        if (view === 'Traces') await page.getByRole('button', { name: 'Preview sample data', exact: true }).click();
        await page.evaluate(() => document.fonts.ready);
        await noOverflow(page);
        await page.screenshot({ path: join(output, `${viewport.width}-${view.toLowerCase()}.png`) });
      }
    } finally { await page.close(); }
  });
}
