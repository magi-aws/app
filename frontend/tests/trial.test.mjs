import assert from 'node:assert/strict';
import { test } from 'node:test';
import { startBrowserFixture } from './support/browser-fixture.mjs';

test('isolated viewer, escaped messages, competing tabs and confirmed deletion', { timeout: 60000 }, async () => {
  const fixture = await startBrowserFixture();
  try {
    const context = await fixture.browser.newContext();
    const external = [];
    await context.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin === fixture.baseURL) return route.continue();
      external.push(url.href);
      return route.abort();
    });
    const page = await context.newPage();
    const send = async (tab, text) => {
      await tab.locator('#message').fill(text);
      await tab.getByRole('button', { name: 'Send', exact: true }).click();
    };
    const done = tab => tab.locator('.result[data-status=SUCCEEDED]').waitFor();
    await page.goto(fixture.baseURL);
    await page.locator('.survey .delegate').click();
    await send(page, 'Create a private S3 bucket in Tokyo.');
    await page.getByRole('button', { name: /^(Create the code|Tạo code)$/ }).click();
    await done(page);
    const frame = page.frameLocator('.drawio-frame');
    await frame.getByText('Amazon S3', { exact: true }).first().waitFor();
    assert.equal(await frame.locator('body').evaluate(() => window.origin), 'null');
    await page.evaluate(() => new Promise(resolve => {
      const viewer = document.querySelector('.drawio-frame').contentWindow;
      window.addEventListener('message', event => {
        if (event.source === viewer && event.data.type === 'magi.drawio.error') resolve();
      });
      viewer.postMessage({ type: 'magi.drawio.open',
        xml: '<mxfile><diagram><script>parent.alert(1)</script><image href="http://localhost/"/></diagram></mxfile>' }, '*');
    }));
    const second = await context.newPage();
    await second.goto(fixture.baseURL);
    await done(second);
    const tabs = [page, second];
    const drafts = ['What is S3?', 'What is AWS Lambda?'];
    const responses = tabs.map(tab => tab.waitForResponse(r => r.url().endsWith('/messages') && r.request().method() === 'POST'));
    await Promise.all(tabs.map((tab, index) => send(tab, drafts[index])));
    const codes = (await Promise.all(responses)).map(response => response.status());
    assert.deepEqual([...codes].sort(), [200, 409]);
    const loser = codes.indexOf(409);
    await tabs[loser].getByText('Another tab updated this conversation').waitFor();
    assert.equal(await tabs[loser].locator('#message').inputValue(), drafts[loser]);
    const winner = tabs[codes.indexOf(200)];
    const html = '<svg onload="alert(1)"></svg> <img src="http://169.254.169.254/"> [link](http://localhost/) 🪣';
    const sent = winner.waitForResponse(r => r.url().endsWith('/messages'));
    await send(winner, html);
    assert.equal((await sent).status(), 200);
    await winner.getByText(html, { exact: true }).first().waitFor();
    assert.equal(await winner.locator('.user-turn img, .user-turn a, .user-turn [onload]').count(), 0);
    assert.deepEqual(external, []);
    for (const confirm of [false, true]) {
      await winner.getByRole('button', { name: 'Settings', exact: true }).click();
      await winner.getByRole('button', { name: 'Delete conversation' }).click();
      await winner.getByRole('dialog', { name: 'Delete conversation' }).getByRole('button', { name: confirm ? 'Delete conversation' : 'Cancel' }).click();
      if (!confirm) assert.equal(await winner.locator('.recent-run').count(), 1);
    }
    await winner.getByText('No conversations yet').waitFor();
    await winner.reload();
    await winner.getByText('No conversations yet').waitFor();
  } finally {
    await fixture.close();
  }
});
