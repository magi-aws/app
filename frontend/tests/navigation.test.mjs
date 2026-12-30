import { openSettings } from './support/browser-fixture.mjs';
import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { pickPreference, startBrowserFixture } from './support/browser-fixture.mjs';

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
    await page.locator('.survey .delegate').click();
    const composer = page.getByRole('textbox', { name: 'Write a message' });
    await composer.fill('Keep my draft');
    await composer.press('/');
    assert.equal(await composer.inputValue(), 'Keep my draft/');
    assert.equal(await page.getByRole('dialog', { name: 'Quick search', exact: true }).count(), 0);
    await page.keyboard.press('Control+k');
    const search = page.getByRole('combobox', { name: 'Search pages and conversations' });
    await search.fill('guide');
    assert.equal(await page.getByRole('dialog', { name: 'Quick search', exact: true }).getByRole('option').count(), 1);
    await search.press('Escape');
    await page.getByRole('button', { name: 'Quick search', exact: true }).focus();
    await page.keyboard.press('/');
    await search.fill('Assistant');
    await search.press('Enter');
    assert.equal(await composer.inputValue(), 'Keep my draft/');
    assert.deepEqual(errors, []);
  } finally { await page.close(); }
});

test('collapsed sidebar persists and peeks on hover or keyboard focus without moving the page', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
  try {
    await page.goto(fixture.baseURL);
    await page.getByRole('button', { name: 'Collapse sidebar', exact: true }).click();
    await page.getByRole('heading', { name: 'New chat', exact: true }).click();
    await page.mouse.move(1000, 100);
    await waitCollapsed(page, true);
    const sidebar = page.getByRole('complementary', { name: 'Recent chats' });
    assert.deepEqual(await sidebar.locator(".sidebar-account").evaluateAll(rows => rows.map(row => row.ariaLabel || row.title)), ['How to use', 'Settings']);
    assert.equal(await sidebar.locator(".sidebar-account .sidebar-nav-label").first().isVisible(), false);
    assert.equal(await sidebar.locator(".brand-copy").textContent(), "MAGI");
    await page.waitForFunction(() => !document.querySelector('.sidebar').classList.contains('is-peeking'));
    assert.ok((await sidebar.boundingBox()).width < 90);
    const shellX = (await page.locator('.shell').boundingBox()).x;
    await sidebar.hover({ position: { x: 30, y: 95 } });
    await page.waitForFunction(() => document.querySelector('.sidebar').classList.contains('is-peeking'));
    assert.equal((await sidebar.boundingBox()).width, 224);
    assert.equal((await page.locator('.shell').boundingBox()).x, shellX);
    await page.mouse.move(1000, 100);
    await page.waitForFunction(() => !document.querySelector('.sidebar').classList.contains('is-peeking'));
    await page.getByRole('button', { name: 'New chat', exact: true }).focus();
    await page.waitForFunction(() => document.querySelector('.sidebar').classList.contains('is-peeking'));
    await page.getByRole('button', { name: 'Expand sidebar', exact: true }).click();
    await waitCollapsed(page, false);
    await page.getByRole('button', { name: 'Collapse sidebar', exact: true }).click();
    await page.reload();
    await waitCollapsed(page, true);
    await page.getByRole('heading', { name: 'New chat', exact: true }).click();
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
    assert.equal(await page.getByRole('option', { name: /^New chat/, selected: true }).count(), 1);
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

test('mobile menu remains full width after desktop collapse and closes after choosing a destination', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 390, height: 844 }, reducedMotion: 'reduce' });
  try {
    await page.addInitScript(() => window === window.top && localStorage.setItem('magi.sidebar.collapsed', 'true'));
    await page.goto(fixture.baseURL);
    await page.getByRole('button', { name: 'Open navigation', exact: true }).click();
    const sidebar = page.getByRole('dialog', { name: 'Recent chats' });
    assert.ok((await sidebar.boundingBox()).width >= 280);
    await sidebar.getByRole('button', { name: 'New chat', exact: true }).click();
    assert.equal(await page.getByRole('button', { name: 'Open navigation' }).getAttribute('aria-expanded'), 'false');
    await page.getByRole('button', { name: 'Open navigation', exact: true }).click();
    await page.getByRole('button', { name: 'Quick search', exact: true }).click();
    const search = page.getByRole('combobox', { name: 'Search pages and conversations' });
    await search.fill('Assistant');
    await search.press('Enter');
    await page.getByRole('heading', { name: 'New chat', exact: true }).waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
    await page.getByRole('button', { name: 'Open navigation', exact: true }).click();
    await page.getByRole('button', { name: 'Dismiss navigation', exact: true }).click({ position: { x: 380, y: 100 } });
    assert.equal(await page.getByRole('button', { name: 'Open navigation' }).getAttribute('aria-expanded'), 'false');
  } finally { await page.close(); }
});

// The start page has no results to switch between, so open a saved chat first.
async function openSavedChat(page) {
  const prompt = 'Create a private S3 bucket in Tokyo.';
  const response = await fetch(fixture.baseURL + '/api/v1/runs', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: prompt }),
  });
  assert.ok(response.ok);
  const { run_id: id } = await response.json();
  await page.addInitScript(({ id, prompt }) => window === window.top && localStorage.setItem('iac-studio.runs', JSON.stringify({
    active: id, runs: [{ id, prompt }],
  })), { id, prompt });
}

test('the start page shows no empty result tabs', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 900 } });
  try {
    await page.goto(fixture.baseURL);
    await page.locator('.starter-prompt').first().waitFor();
    assert.equal(await page.getByRole('navigation', { name: 'Workspace views' }).count(), 0);
    assert.equal(await page.locator('.result, .connection-status, .chat-toggle').count(), 0);
    const chat = await page.locator('.assistant').boundingBox();
    const shell = await page.locator('.shell').boundingBox();
    assert.equal(chat.x + chat.width / 2, shell.x + shell.width / 2);
    await page.locator('.survey .delegate').click();
    const composer = page.locator('#message');
    const initial = (await composer.boundingBox()).height;
    assert.equal(initial, 32);
    await composer.fill('line one\nline two');
    assert.ok((await composer.boundingBox()).height > initial);
    await composer.clear();
    assert.equal((await composer.boundingBox()).height, initial);
    const settings = page.getByRole('button', { name: 'Chat options', exact: true });
    await settings.press('Enter');
    await page.getByRole('button', { name: 'Conversation context' }).waitFor();
    await page.keyboard.press('Escape');
    assert.equal(await settings.evaluate(button => button === document.activeElement), true);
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
    assert.equal(await views.getByRole('button', { name: 'Source code', exact: true }).getAttribute('aria-current'), 'true');
    await page.keyboard.press('End');
    assert.equal(await views.getByRole('button', { name: 'Monthly cost', exact: true }).getAttribute('aria-current'), 'true');
    await page.keyboard.press('Home');
    assert.equal(await views.getByRole('button', { name: 'Architecture', exact: true }).getAttribute('aria-current'), 'true');
    await page.getByRole('textbox', { name: 'Write a message' }).fill('Draft message');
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
    const input = page.getByRole('textbox', { name: 'Write a message' });
    await input.fill('Keep this exact draft');
    const views = page.getByRole('navigation', { name: 'Workspace views' });
    await views.getByRole('button', { name: 'Source code', exact: true }).click();
    assert.equal(new URL(page.url()).hash, '#/assistant/terraform');
    await views.getByRole('button', { name: 'Monthly cost', exact: true }).click();
    await page.goBack();
    await page.waitForFunction(() => document.querySelector('.tabs button[aria-current="true"]')?.textContent === 'Source code');
    assert.equal(await input.inputValue(), 'Keep this exact draft');
    await page.goForward();
    await page.waitForFunction(() => document.querySelector('.tabs button[aria-current="true"]')?.textContent === 'Monthly cost');
    await page.reload();
    await views.getByRole('button', { name: 'Monthly cost', exact: true }).waitFor();
    assert.equal(await views.getByRole('button', { name: 'Monthly cost', exact: true }).getAttribute('aria-current'), 'true');
    assert.match(await page.title(), /^MAGI · Monthly cost /);
    await views.getByRole('button', { name: 'Monthly cost', exact: true }).click();
    await pickPreference(page.getByRole('group', { name: 'Interface language' }), 'vi');
    await page.waitForFunction(() => document.title.startsWith('MAGI · Chi phí tháng'));
    assert.equal(writes, 0);
  } finally { await page.close(); }
});

test('mobile output deep links and conversation switch share the same URL state', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 320, height: 700 } });
  try {
    await openSavedChat(page);
    await page.goto(fixture.baseURL + '/#/assistant/terraform');
    const panels = page.getByRole('navigation', { name: 'Main panels' });
    await panels.getByRole('button', { name: 'Results', exact: true }).waitFor();
    assert.equal(await panels.getByRole('button', { name: 'Results', exact: true }).getAttribute('aria-pressed'), 'true');
    assert.equal(await page.getByRole('navigation', { name: 'Workspace views' }).getByRole('button', { name: 'Source code', exact: true }).getAttribute('aria-current'), 'true');
    await panels.getByRole('button', { name: 'Conversation', exact: true }).click();
    assert.equal(new URL(page.url()).hash, '#/assistant/terraform?panel=conversation');
    await page.getByRole('textbox', { name: 'Write a message' }).fill('A draft while reviewing Terraform');
    await page.goBack();
    await page.waitForFunction(() => document.querySelector('.workspace').dataset.panel === 'workspace');
    await page.goForward();
    await page.waitForFunction(() => document.querySelector('.workspace').dataset.panel === 'conversation');
    assert.equal(await page.getByRole('textbox', { name: 'Write a message' }).inputValue(), 'A draft while reviewing Terraform');
    await page.reload();
    await page.getByRole('textbox', { name: 'Write a message' }).waitFor();
    assert.equal(await panels.getByRole('button', { name: 'Conversation', exact: true }).getAttribute('aria-pressed'), 'true');
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 320);
  } finally { await page.close(); }
});

test('chat divider remembers its size and collapsing preserves the draft', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 900 } });
  try {
    await openSavedChat(page);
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
    await openSettings(page);
    const appearance = page.getByRole('group', { name: 'Appearance' });
    await appearance.getByRole('button', { pressed: true }).press('d');
    await page.keyboard.press('Enter');
    assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark');
    await page.keyboard.press('Home');
    assert.equal(await appearance.getByRole('button', { name: 'Light' }).evaluate(el => el === document.activeElement), true);
    await page.getByRole('button', { name: 'Back to chat' }).click();
    assert.equal(await page.locator('#message').inputValue(), 'Keep this draft');
    assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark');
  } finally { await page.close(); }
});

test('chats can be renamed and deleted from the list', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
  try {
    for (const text of ['Create a private S3 bucket in Tokyo.', 'What is Amazon S3?']) {
      const made = await page.request.post(fixture.baseURL + '/api/v1/conversations', {
        data: { text, context: [] }, headers: { 'Idempotency-Key': crypto.randomUUID() } });
      assert.ok(made.ok(), await made.text());
    }
    await page.goto(fixture.baseURL);
    const chats = page.getByRole('navigation', { name: 'Chat history' });
    await chats.getByRole('heading', { name: 'Today' }).waitFor();
    const row = chats.locator('.recent-row').filter({ hasText: 'Private S3 bucket · Tokyo' }).first();
    await row.hover();
    await row.getByRole('button', { name: /^Options for/ }).click();
    if (process.env.SHOT) await page.screenshot({ path: process.env.SHOT });
    await page.getByRole('button', { name: 'Rename' }).click();
    await chats.getByRole('textbox', { name: 'Chat name' }).fill('Team photos');
    const saved = page.waitForResponse(response => response.url().endsWith('/title'));
    await page.keyboard.press('Enter');
    await chats.getByText('Team photos').waitFor();
    assert.ok((await saved).ok());
    await page.reload();
    const renamed = chats.locator('.recent-row').filter({ hasText: 'Team photos' });
    await renamed.click();
    await page.getByRole('heading', { name: 'Team photos', level: 1 }).waitFor();

    // Deleting another chat keeps the open one on screen.
    const other = chats.locator('.recent-row').filter({ hasText: 'What is Amazon S3' }).first();
    const before = await chats.locator('.recent-row').count();
    await other.hover();
    await other.getByRole('button', { name: /^Options for/ }).click();
    await page.locator('.chat-menu').getByRole('button', { name: 'Delete' }).click();
    const dialog = page.getByRole('dialog', { name: 'Delete conversation' });
    await dialog.getByText('What is Amazon S3').waitFor();
    await dialog.getByRole('button', { name: 'Delete conversation' }).click();
    await page.waitForFunction(count => document.querySelectorAll('.recent-row').length === count, before - 1);
    await page.getByRole('heading', { name: 'Team photos', level: 1 }).waitFor();
  } finally { await page.close(); }
});

test('a saved chat shows each survey question with its answer', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
  page.setDefaultTimeout(8000);
  try {
    await page.goto(fixture.baseURL);
    await page.getByRole('button', { name: /^File storage/ }).click();
    for (const label of ['Just me', 'Yes, keep previous versions', 'Japan']) await page.locator('.survey-form label').filter({ hasText: label }).click();
    await page.getByRole('button', { name: 'Submit answers' }).click();
    const reply = page.locator('.user-turn .answered').first();
    await page.locator('.user-turn[data-pending]').waitFor({ state: 'hidden' });
    await page.reload();
    await reply.waitFor();
    assert.deepEqual(await reply.locator('dt').allInnerTexts(), ['What do you need?', 'Who needs to open these files?',
      'Do you need to recover deleted or overwritten files?', 'Where are most of your users?']);
    assert.deepEqual(await reply.locator('dd').allInnerTexts(), ['File storage', 'Just me', 'Yes, keep previous versions', 'Japan']);
  } finally { await page.close(); }
});
