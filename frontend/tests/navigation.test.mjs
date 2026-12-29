import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { pick, startBrowserFixture } from './support/browser-fixture.mjs';

let fixture;
before(async () => { fixture = await startBrowserFixture(); });
after(async () => { await fixture?.close(); });

async function waitCollapsed(page, collapsed) {
  await page.waitForFunction((value) => document.querySelector('.layout')?.dataset.sidebarCollapsed === String(value), collapsed);
}

test('quick search, deep links and browser history preserve the current draft', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  try {
    await page.goto(fixture.baseURL);
    const composer = page.getByRole('textbox', { name: 'Message MAGI-AWS' });
    await composer.fill('Keep my draft');
    await composer.press('/');
    assert.equal(await composer.inputValue(), 'Keep my draft/');
    assert.equal(await page.getByRole('dialog', { name: 'Quick search', exact: true }).count(), 0);
    await page.keyboard.press('Control+k');
    const search = page.getByRole('combobox', { name: 'Search pages and conversations' });
    await search.fill('metrics');
    assert.equal(await page.getByRole('dialog', { name: 'Quick search', exact: true }).getByRole('option').count(), 1);
    await search.press('Enter');
    await page.getByRole('heading', { name: 'Metrics', exact: true }).waitFor();
    assert.equal(new URL(page.url()).hash, '#/observability/metrics');
    await page.locator('.breadcrumb-parent').click();
    await page.getByRole('heading', { name: 'Observability', exact: true }).waitFor();
    await page.goBack();
    await page.getByRole('heading', { name: 'Metrics', exact: true }).waitFor();
    await page.reload();
    await page.getByRole('heading', { name: 'Metrics', exact: true }).waitFor();
    await page.getByRole('button', { name: 'Assistant', exact: true }).click();
    // Reload intentionally clears unsent drafts. Navigation itself must preserve them.
    await composer.fill('A new unsent message');
    await page.getByRole('button', { name: 'Quick search', exact: true }).focus();
    await page.keyboard.press('/');
    await search.fill('logs');
    await search.press('Enter');
    await page.getByRole('heading', { name: 'Logs', exact: true }).waitFor();
    await page.getByRole('button', { name: 'Assistant', exact: true }).click();
    assert.equal(await composer.inputValue(), 'A new unsent message');
    assert.deepEqual(errors, []);
  } finally { await page.close(); }
});

test('collapsed sidebar persists and peeks on hover or keyboard focus without moving the page', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
  try {
    await page.goto(fixture.baseURL);
    await page.getByRole('button', { name: 'Collapse sidebar', exact: true }).click();
    await page.getByRole('heading', { name: 'Infrastructure', exact: true }).click();
    await page.mouse.move(1000, 100);
    await waitCollapsed(page, true);
    const sidebar = page.getByRole('complementary', { name: 'Recent chats' });
    await page.waitForFunction(() => !document.querySelector('.sidebar').classList.contains('is-peeking'));
    assert.ok((await sidebar.boundingBox()).width < 90);
    const shellX = (await page.locator('.shell').boundingBox()).x;
    await sidebar.hover({ position: { x: 30, y: 95 } });
    await page.waitForFunction(() => document.querySelector('.sidebar').classList.contains('is-peeking'));
    assert.ok((await sidebar.boundingBox()).width > 230);
    assert.equal((await page.locator('.shell').boundingBox()).x, shellX);
    await page.mouse.move(1000, 100);
    await page.waitForFunction(() => !document.querySelector('.sidebar').classList.contains('is-peeking'));
    await page.getByRole('button', { name: 'Assistant', exact: true }).focus();
    await page.waitForFunction(() => document.querySelector('.sidebar').classList.contains('is-peeking'));
    await page.getByRole('button', { name: 'Expand sidebar', exact: true }).click();
    await waitCollapsed(page, false);
    await page.getByRole('button', { name: 'Collapse sidebar', exact: true }).click();
    await page.reload();
    await waitCollapsed(page, true);
    await page.getByRole('heading', { name: 'Infrastructure', exact: true }).click();
    await page.keyboard.press('t');
    await page.keyboard.press('s');
    await waitCollapsed(page, false);
  } finally { await page.close(); }
});

test('quick search supports keyboard selection, empty states, Escape and outside dismissal', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
  try {
    await page.goto(fixture.baseURL);
    const trigger = page.getByRole('button', { name: 'Quick search', exact: true });
    await trigger.click();
    const search = page.getByRole('combobox', { name: 'Search pages and conversations' });
    await search.press('ArrowDown');
    assert.equal(await page.getByRole('option', { name: /^Overview/, selected: true }).count(), 1);
    await search.fill('nothing-will-match-9482');
    await page.getByText('No matching pages or conversations.', { exact: true }).waitFor();
    await search.press('Escape');
    assert.equal(await trigger.evaluate((element) => element === document.activeElement), true);
    await trigger.click();
    await search.waitFor({ state: 'visible' });
    assert.equal(await search.inputValue(), '');
    await page.mouse.click(5, 5);
    assert.equal(await page.getByRole('dialog', { name: 'Quick search', exact: true }).count(), 0);
  } finally { await page.close(); }
});

test('mobile menu remains full width after desktop collapse and opens real nested destinations', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 390, height: 844 }, reducedMotion: 'reduce' });
  try {
    await page.addInitScript(() => localStorage.setItem('magi.sidebar.collapsed', 'true'));
    await page.goto(fixture.baseURL);
    await page.getByRole('button', { name: 'Open navigation', exact: true }).click();
    const sidebar = page.getByRole('dialog', { name: 'Recent chats' });
    assert.ok((await sidebar.boundingBox()).width >= 280);
    await sidebar.getByRole('button', { name: 'Expand observability menu', exact: true }).click();
    await sidebar.getByRole('navigation', { name: 'Observability sections' }).getByRole('button', { name: 'Connections', exact: true }).click();
    await page.getByRole('heading', { name: 'Connections', exact: true }).first().waitFor();
    assert.equal(await page.getByRole('button', { name: 'Open navigation' }).getAttribute('aria-expanded'), 'false');
    await page.getByRole('button', { name: 'Open quick search', exact: true }).click();
    const search = page.getByRole('combobox', { name: 'Search pages and conversations' });
    await search.fill('Assistant');
    await search.press('Enter');
    await page.getByRole('heading', { name: 'Infrastructure', exact: true }).waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
    await page.getByRole('button', { name: 'Open navigation', exact: true }).click();
    await page.getByRole('button', { name: 'Dismiss navigation', exact: true }).click({ position: { x: 380, y: 100 } });
    assert.equal(await page.getByRole('button', { name: 'Open navigation' }).getAttribute('aria-expanded'), 'false');
  } finally { await page.close(); }
});

// The start page has no results to switch between, so open a saved chat first.
async function openSavedChat(page) {
  const response = await fetch(`${fixture.baseURL}/api/v1/conversations`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: 'What is S3?' }),
  });
  assert.ok(response.ok);
  const { conversation_id: id } = await response.json();
  await page.addInitScript(id => localStorage.setItem('iac-studio.runs', JSON.stringify({
    active: id, runs: [{ id, prompt: 'What is S3?', kind: 'conversation', status: 'READY' }],
  })), id);
}

test('the start page shows no empty result tabs', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 900 } });
  try {
    await page.goto(fixture.baseURL);
    await page.locator('.starter-prompt').first().waitFor();
    assert.equal(await page.getByRole('navigation', { name: 'Workspace views' }).count(), 0);
  } finally { await page.close(); }
});

test('view controls support arrow keys, Home and End with visible button feedback', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
  try {
    await openSavedChat(page);
    await page.goto(fixture.baseURL);
    const views = page.getByRole('navigation', { name: 'Workspace views' });
    await views.getByRole('button', { name: 'Architecture', exact: true }).focus();
    await page.keyboard.press('ArrowRight');
    assert.equal(await views.getByRole('button', { name: 'IaC', exact: true }).getAttribute('aria-current'), 'true');
    await page.keyboard.press('End');
    assert.equal(await views.getByRole('button', { name: 'Monthly cost', exact: true }).getAttribute('aria-current'), 'true');
    await page.keyboard.press('Home');
    assert.equal(await views.getByRole('button', { name: 'Architecture', exact: true }).getAttribute('aria-current'), 'true');
    await page.getByRole('textbox', { name: 'Message MAGI-AWS' }).fill('Draft message');
    const send = page.getByRole('button', { name: 'Send', exact: true });
    await page.mouse.move(1000, 100);
    const normal = await send.evaluate((el) => getComputedStyle(el).backgroundColor);
    await send.hover();
    const hover = await send.evaluate((el) => getComputedStyle(el).backgroundColor);
    await page.mouse.down();
    const pressed = await send.evaluate((el) => getComputedStyle(el).backgroundColor);
    await page.mouse.move(1000, 100);
    await page.mouse.up();
    assert.notEqual(normal, hover);
    assert.notEqual(hover, pressed);
  } finally { await page.close(); }
});

test('output URLs preserve tabs on reload and Back/Forward without sending work', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 900 } });
  try {
    let writes = 0;
    page.on('request', (request) => { if (request.url().includes('/api/') && request.method() === 'POST') writes++; });
    await openSavedChat(page);
    await page.goto(fixture.baseURL);
    const input = page.getByRole('textbox', { name: 'Message MAGI-AWS' });
    await input.fill('Keep this exact draft');
    const views = page.getByRole('navigation', { name: 'Workspace views' });
    await views.getByRole('button', { name: 'IaC', exact: true }).click();
    assert.equal(new URL(page.url()).hash, '#/assistant/terraform');
    await views.getByRole('button', { name: 'Checklist', exact: true }).click();
    await page.goBack();
    await page.waitForFunction(() => document.querySelector('.tabs button[aria-current="true"]')?.textContent === 'IaC');
    assert.equal(await input.inputValue(), 'Keep this exact draft');
    await page.goForward();
    await page.waitForFunction(() => document.querySelector('.tabs button[aria-current="true"]')?.textContent === 'Checklist');
    await page.reload();
    await views.getByRole('button', { name: 'Checklist', exact: true }).waitFor();
    assert.equal(await views.getByRole('button', { name: 'Checklist', exact: true }).getAttribute('aria-current'), 'true');
    assert.match(await page.title(), /^Checklist .* MAGI-AWS$/);
    await views.getByRole('button', { name: 'Monthly cost', exact: true }).click();
    await pick(page.getByRole('combobox', { name: 'Interface language' }), 'vi');
    await page.waitForFunction(() => document.title.startsWith('Chi phí tháng |'));
    assert.equal(writes, 0);
  } finally { await page.close(); }
});

test('mobile output deep links and conversation switch share the same URL state', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 320, height: 700 } });
  try {
    await page.goto(fixture.baseURL + '/#/assistant/terraform');
    const panels = page.getByRole('navigation', { name: 'Main panels' });
    await panels.getByRole('button', { name: 'Results', exact: true }).waitFor();
    assert.equal(await panels.getByRole('button', { name: 'Results', exact: true }).getAttribute('aria-pressed'), 'true');
    assert.equal(await page.getByRole('navigation', { name: 'Workspace views' }).getByRole('button', { name: 'IaC', exact: true }).getAttribute('aria-current'), 'true');
    await panels.getByRole('button', { name: 'Conversation', exact: true }).click();
    assert.equal(new URL(page.url()).hash, '#/assistant/terraform?panel=conversation');
    await page.getByRole('textbox', { name: 'Message MAGI-AWS' }).fill('A draft while reviewing Terraform');
    await page.goBack();
    await page.waitForFunction(() => document.querySelector('.workspace').dataset.panel === 'workspace');
    await page.goForward();
    await page.waitForFunction(() => document.querySelector('.workspace').dataset.panel === 'conversation');
    assert.equal(await page.getByRole('textbox', { name: 'Message MAGI-AWS' }).inputValue(), 'A draft while reviewing Terraform');
    await page.reload();
    await page.getByRole('textbox', { name: 'Message MAGI-AWS' }).waitFor();
    assert.equal(await panels.getByRole('button', { name: 'Conversation', exact: true }).getAttribute('aria-pressed'), 'true');
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 320);
  } finally { await page.close(); }
});

test('chat divider remembers its size and collapsing preserves the draft', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 900 } });
  try {
    await page.goto(fixture.baseURL + "/#/assistant/terraform");
    const divider = page.getByRole('separator', { name: 'Chat width' });
    await divider.press('ArrowRight');
    const chat = page.locator('.assistant');
    assert.equal((await chat.boundingBox()).width, 376);
    await page.reload();
    await divider.waitFor();
    assert.equal((await chat.boundingBox()).width, 376);
    await page.locator('#message').fill('Keep this draft');
    const toggle = page.getByRole('button', { name: 'Toggle chat' });
    await toggle.click();
    assert.equal(await chat.isVisible(), false);
    await toggle.click();
    assert.equal(await page.locator('#message').inputValue(), 'Keep this draft');
    const appearance = page.getByRole('combobox', { name: 'Appearance' });
    await appearance.press('d');
    await appearance.press('Enter');
    assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark');
    await appearance.press('Home');
    await appearance.press('Escape');
    assert.equal(await appearance.getAttribute('aria-expanded'), 'false');
    assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark');
  } finally { await page.close(); }
});
