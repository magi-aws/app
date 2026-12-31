import assert from 'node:assert/strict';
import { test } from 'node:test';
import { startBrowserFixture } from './support/browser-fixture.mjs';

test('app facts survive reload and the chosen fallback requires confirmation', async t => {
  const fixture = await startBrowserFixture();
  t.after(() => fixture.close());
  for (const locale of ['vi', 'en']) {
    const vi = locale === 'vi';
    const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 900 }, locale, colorScheme: vi ? 'light' : 'dark' });
    page.setDefaultTimeout(12000);
    const capture = async name => {
      if (process.env.QA1_EVIDENCE)
        await page.screenshot({ animations: 'disabled', path: process.env.QA1_EVIDENCE + '/' + name + '-' + locale + '.png' });
    };
    await page.goto(fixture.baseURL);
    const input = page.locator('.survey input').first();
    await input.fill(vi ? 'Mình muốn làm app đặt hàng cho 15 nhân viên ở Hà Nội' : 'An app for orders from 15 staff in Hanoi');
    await input.press('Enter');
    const form = page.locator('.app-questions');
    await form.waitFor();
    assert.equal(await form.locator('.default-badge').count(), 0);
    assert.equal(await form.locator('fieldset:visible').count(), 1);
    assert.ok(await form.locator('input[name=needs]').nth(2).isChecked());
    await capture('questions');
    await form.locator('input[name=uptime]').first().check();
    await page.reload();
    await form.waitFor();
    assert.ok(await form.locator('input[name=uptime]').first().isChecked());
    await form.locator('summary').click();
    assert.ok(await form.locator('input[name=code]').nth(1).isChecked());
    await form.locator('summary').click();
    await form.locator('button').click();
    await page.locator('.plan-options').waitFor();
    assert.equal(await form.locator('.default-badge').count(), 1);
    assert.equal(await form.locator('input:checked').count(), 0);
    assert.equal(await form.locator('h2').innerText(), vi ? 'Chọn phương án' : 'Choose a design');
    for (const option of await form.locator('label').all()) {
      const text = await option.innerText();
      assert.equal(text.match(/USD\//g)?.length, 1);
      assert.match(text, /Application Load Balancer/);
    }
    assert.match(await form.locator('label').first().innerText(), /56 USD/);
    await capture('designs');
    await form.locator('input').first().check();
    await form.locator('button').click();
    await page.locator('.design-card').waitFor();
    await page.reload();
    await page.locator('.design-card').waitFor();
    assert.match(await page.locator('.design-card').innerText(), /RDS.*USD.*HTTPS/s);
    const saved = await page.locator('.chat-log').innerText();
    assert.doesNotMatch(saved, /lưu ý thêm|Anything else/);
    assert.equal(saved.split(vi ? 'Khi server bị lỗi' : 'If a server fails').length, 2);
    assert.match(await page.locator('.evidence').innerText(), /15 (?:nhân viên|staff|people|users)/);
    await capture('summary');
    await page.locator('.design-card .delegate').first().click();
    await form.locator('input[name=needs][type=checkbox]').first().check();
    await form.locator('button').click();
    await page.locator('.design-card .evidence').getByText('CloudFront', { exact: true }).waitFor();
    await page.close();
  }
});
