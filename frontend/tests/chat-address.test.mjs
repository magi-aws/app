import assert from 'node:assert/strict';
import { test } from 'node:test';
import { startBrowserFixture } from './support/browser-fixture.mjs';

test('chat addresses open independently, restore history and send the exact chip once', async t => {
  const fixture = await startBrowserFixture();
  t.after(() => fixture.close());
  const page = await fixture.browser.newPage({ locale: 'vi' });
  page.setDefaultTimeout(10000);
  await page.goto(fixture.baseURL);
  const idea = page.getByLabel('Kể mình nghe bạn định làm gì');
  await idea.fill('Tạo S3 riêng tư ở Tokyo');
  await idea.press('Enter');
  await page.locator('.design-card').waitFor();
  const url = page.url();
  assert.match(url, /\/c\/[0-9a-f]{32}$/);
  const chip = 'Tốn khoảng bao nhiêu mỗi tháng?';
  const posted = page.waitForRequest(r => r.method() === 'POST' && r.url().endsWith('/messages'));
  await page.getByRole('button', { name: chip }).click();
  assert.equal((await posted).postDataJSON().text, chip);
  await page.getByText(/dung lượng lưu/).first().waitFor();
  await page.reload();
  await page.locator('.design-card').waitFor();
  assert.equal(await page.getByRole('button', { name: chip }).count(), 0);
  await page.getByRole('button', { name: 'Tạo code', exact: true }).click();
  await page.locator('.result[data-status=SUCCEEDED]').waitFor();
  await page.getByRole('button', { name: 'Source code', exact: true }).click();
  await page.waitForURL(url + '/terraform');
  const second = await fixture.browser.newPage({ locale: 'vi' });
  second.setDefaultTimeout(10000);
  await second.goto(page.url());
  await second.locator('.source:visible').first().waitFor();
  await page.locator('.new-run').click();
  assert.equal(new URL(page.url()).pathname, '/');
  await page.goBack();
  await page.locator('.source:visible').first().waitFor();
  await page.goForward();
  await idea.waitFor();
  await page.goto(fixture.baseURL + '/c/' + '0'.repeat(32));
  await page.getByText('Không tìm thấy đoạn chat này', { exact: false }).waitFor();
  for (const path of ['/assets/missing.js', '/api/v1/missing', '/missing']) {
    assert.equal((await page.request.get(fixture.baseURL + path)).status(), 404);
  }
});
