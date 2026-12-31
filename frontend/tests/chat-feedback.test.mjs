import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { startBrowserFixture } from './support/browser-fixture.mjs';

let fixture;
before(async () => { fixture = await startBrowserFixture(); });
after(async () => { await fixture?.close(); });

function gate() {
  let release;
  const promise = new Promise(resolve => { release = resolve; });
  return { promise, release };
}

test('send immediately clears the composer and displays one pending message before a slow backend reply', async () => {
  for (const [width, height] of [[1440, 900], [320, 700]]) {
    const page = await fixture.browser.newPage({ viewport: { width, height }, reducedMotion: 'reduce' });
    const held = gate();
    let posts = 0;
    try {
      await page.route('**/api/v1/conversations', async route => {
        if (route.request().method() !== 'POST') return route.continue();
        posts++;
        await held.promise;
        await route.continue();
      });
      await page.goto(fixture.baseURL);
      await page.locator('.survey .delegate').click();
      const composer = page.getByRole('textbox', { name: 'Write a message' });
      const text = 'Explain how S3 stores files.';
      await composer.fill(text);
      await composer.press('Enter');
      await page.locator('.user-turn[data-pending="true"]').waitFor();
      assert.equal(await composer.inputValue(), '');
      assert.equal(await page.locator('.user-turn .message-body').innerText(), text);
      await page.locator('.working').getByText('Reading your request…', { exact: true }).waitFor();
      assert.equal(await page.getByRole('heading', { name: 'What do you want to build on AWS?', exact: true }).count(), 0);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
      assert.equal(await page.evaluate(() => document.documentElement.scrollHeight), height);
      await page.screenshot({ path: `/tmp/magi-chat-pending-${width}.png` });
      held.release();
      await page.locator('.assistant-turn .message-body').waitFor();
      await page.locator('.user-turn[data-pending]').waitFor({ state: 'hidden' });
      assert.equal(await page.locator('.user-turn').count(), 1);
      assert.equal(posts, 1);
      assert.equal(await composer.inputValue(), '');
      await page.screenshot({ path: `/tmp/magi-chat-compact-${width}.png` });
    } finally { held.release(); await page.close(); }
  }
});

test('a server refresh during a delayed follow-up response does not duplicate the optimistic message', async () => {
  const page = await fixture.browser.newPage();
  const held = gate(), persisted = gate();
  try {
    await page.goto(fixture.baseURL);
    await page.locator('.survey .delegate').click();
    const composer = page.getByRole('textbox', { name: 'Write a message' });
    await composer.fill('What is S3?');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await page.locator('.assistant-turn .message-body').waitFor();
    await page.route('**/api/v1/conversations/*/messages', async route => {
      const response = await route.fetch();
      persisted.release();
      await held.promise;
      await route.fulfill({ response });
    });
    const text = 'Explain S3 versioning.';
    await composer.fill(text);
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await persisted.promise;
    await page.locator('[popovertarget=settings]').click();
    await page.getByRole('button', { name: 'Conversation context', exact: true }).click();
    await page.getByRole('dialog').waitFor();
    await page.keyboard.press('Escape');
    await page.locator('.user-turn[data-pending]').waitFor({ state: 'hidden' });
    assert.equal(await page.locator('.user-turn .message-body').filter({ hasText: text }).count(), 1);
    held.release();
    await page.getByRole('button', { name: 'Send', exact: true }).waitFor();
    assert.equal(await page.locator('.user-turn .message-body').filter({ hasText: text }).count(), 1);
    assert.equal(await composer.inputValue(), '');
  } finally { held.release(); await page.close(); }
});

test('a failed send restores its text and a manual retry reuses its idempotency key', async () => {
  const page = await fixture.browser.newPage();
  const keys = [];
  try {
    await page.route('**/api/v1/conversations', async route => {
      if (route.request().method() !== 'POST') return route.continue();
      keys.push(route.request().headers()['idempotency-key']);
      if (keys.length === 1) return route.fulfill({ status: 503, json: { error: { code: 'ENGINE_UNAVAILABLE' } } });
      await route.continue();
    });
    await page.goto(fixture.baseURL);
    await page.locator('.survey .delegate').click();
    const composer = page.getByRole('textbox', { name: 'Write a message' });
    const text = 'Explain S3.';
    await composer.fill(text);
    const failed = page.waitForResponse(response => response.request().method() === 'POST' && response.status() === 503);
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await failed;
    await page.getByRole('alert').first().waitFor();
    await page.locator('.user-turn[data-pending]').waitFor({ state: 'hidden' });
    assert.equal(await composer.inputValue(), text);
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await page.locator('.assistant-turn .message-body').waitFor();
    assert.equal(keys.length, 2);
    assert.equal(keys[0], keys[1]);
    assert.equal(await page.locator('.user-turn').count(), 1);
    assert.equal(await composer.inputValue(), '');
  } finally { await page.close(); }
});
