import assert from 'node:assert/strict';
import { test } from 'node:test';
import { startBrowserFixture } from './support/browser-fixture.mjs';

test('survey can be skipped, resumed, revised and confirmed by keyboard', async t => {
  const fixture = await startBrowserFixture();
  t.after(() => fixture.close());
  async function open(width, colorScheme, locale = 'vi') {
    const page = await fixture.browser.newPage({ viewport: { width, height: 900 }, locale, colorScheme });
    page.setDefaultTimeout(10000);
    await page.goto(fixture.baseURL);
    await page.locator('.survey').waitFor();
    return page;
  }
  async function capture(page, name) {
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), page.viewportSize().width);
    if (process.env.Q1_EVIDENCE) {
      await page.waitForTimeout(300);
      await page.screenshot({ path: process.env.Q1_EVIDENCE + '/' + name + '.png' });
    }
  }
  const page = await open(1440, 'light');
  const button = name => page.getByRole('button', { name, exact: true });
  await capture(page, 'start');
  await button('Chỗ cất file').press('Enter');
  await button('Đồng nghiệp').waitFor();
  await capture(page, 'access');
  await page.reload();
  await button('Đồng nghiệp').click();
  await button('Hơi phiền').waitFor();
  await capture(page, 'recovery');
  await button('Hơi phiền').click();
  await button('Nhật Bản').waitFor();
  await capture(page, 'files-region');
  await button('Nhật Bản').click();
  await button('Tạo code').waitFor();
  await page.reload();
  await button('Tạo code').waitFor();
  await capture(page, 'summary');
  await button('Sửa').click();
  await button('Quay lại').click();
  await button('Không sao, làm lại được').click();
  await button('Tạo code').waitFor();
  assert.match(await page.locator('.design-card').innerText(), /Tokyo.*Không giữ bản cũ/s);
  await button('Tạo code').press('Enter');
  await page.locator('.result[data-status=SUCCEEDED]').waitFor({ state: 'attached' });
  await page.close();

  for (const [width, goal, name] of [[390, 'Mới có ý tưởng thôi', 'idea'], [820, 'App hoặc cửa hàng online', 'visitors'],
    [1152, 'Máy chủ để tự cài phần mềm', 'region']]) {
    const other = await open(width, 'dark');
    await other.getByRole('button', { name: goal, exact: true }).click();
    await other.locator('.survey:not(.chat-empty)').waitFor();
    if (name === 'region') {
      await other.getByText('Hơi phiền', { exact: true }).click();
      await other.getByText('Nhật Bản', { exact: true }).waitFor();
    }
    await capture(other, name);
    if (name === 'region') {
      await other.getByText('Nhật Bản', { exact: true }).click();
      await other.getByText('Vài chục', { exact: true }).waitFor();
      await capture(other, 'traffic');
    }
    await other.close();
  }
  const english = await open(390, 'light', 'en');
  await capture(english, 'start-en');
  await english.getByRole('button', { name: "Skip, I'll type" }).click();
  assert.equal(await english.locator('.survey').count(), 0);
  await english.locator('#message').fill('Create a private S3 bucket in Tokyo');
  await english.locator('#message').press('Enter');
  await english.locator('.design-card').waitFor();
  await capture(english, 'summary-en');
  await english.close();
});
