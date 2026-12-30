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
  for (const theme of ['light', 'dark']) {
    const page = await open(1440, theme);
    const button = name => page.getByRole('button', { name, exact: true });
    const shot = name => capture(page, theme + '-' + name);
    const option = label => page.getByText(label, { exact: true });
    assert.equal(await page.locator('#message, .result').count(), 0);
    await shot('start');
    await page.keyboard.press('ArrowDown');
    assert.equal(await page.evaluate(() => document.activeElement.tagName), 'BUTTON');
    await page.keyboard.press('3');
    await option('Đồng nghiệp').waitFor();
    await shot('files');
    await option('Đồng nghiệp').click();
    await page.reload();
    await page.getByRole('radio', { name: 'Đồng nghiệp' }).waitFor();
    assert.ok(await page.getByRole('radio', { name: 'Đồng nghiệp' }).isChecked());
    await button('Gửi câu trả lời').click();
    assert.equal(await page.evaluate(() => document.activeElement.id), 'survey-recovery');
    await option('Hơi phiền').click();
    await option('Nhật Bản').click();
    await button('Gửi câu trả lời').click();
    await button('Tạo code').waitFor();
    await page.reload();
    await button('Tạo code').waitFor();
    assert.equal(await page.locator('.design-card details[open]').count(), 0);
    await shot('summary');
    await page.locator('.design-card summary').click();
    await shot('details');
    await button('Sửa').click();
    assert.ok(await page.getByRole('radio', { name: 'Đồng nghiệp' }).isChecked());
    await option('Không sao, làm lại được').click();
    await button('Gửi câu trả lời').click();
    await button('Tạo code').waitFor();
    await page.locator('.design-card summary').click();
    assert.match(await page.locator('.design-card').innerText(), /Tokyo.*Không giữ bản cũ/s);
    await button('CloudFormation').click();
    await button('Tạo code').press('Enter');
    await page.locator('.result[data-status=SUCCEEDED]').waitFor({ state: 'attached' });
    await button('Mã nguồn').click();
    await page.locator('.source:visible').filter({ hasText: 'AWS::S3::Bucket' }).waitFor();
    await shot('cloudformation');
    await page.locator('.new-run').click();
    await button('Mới có ý tưởng thôi').click();
    await shot('idea');
    await button('Quay lại').click();
    await button('Máy chủ để tự cài phần mềm').click();
    await shot('server');
    await button('Quay lại').click();
    await button('App hoặc cửa hàng online').click();
    await shot('visitors');
    await option('Có tài khoản riêng').click();
    await option('Hơi phiền').waitFor();
    await shot('dependent');
    await option('Hơi phiền').click();
    await option('Nhật Bản').click();
    await button('Gửi câu trả lời').click();
    await page.getByText(/chưa có mẫu/).first().waitFor();
    await shot('unsupported');
    await page.close();

    const english = await open(1440, theme, 'en');
    await capture(english, theme + '-start-en');
    await english.getByRole('button', { name: "Skip, I'll type" }).click();
    assert.equal(await english.locator('.survey').count(), 0);
    await capture(english, theme + '-skip');
    const type = async text => {
      await english.locator('#message').fill(text);
      await english.locator('#message').press('Enter');
    };
    await type('A place to store files');
    await english.getByText('Submit answers').waitFor();
    await capture(english, theme + '-form');
    await type('Just me, I need recovery');
    await english.locator('.survey fieldset:only-of-type').waitFor();
    await english.getByText('Japan', { exact: true }).waitFor();
    await english.getByText('Other', { exact: true }).click();
    await english.locator('.survey input[type=text]').fill('Tokyo');
    await capture(english, theme + '-other');
    await english.getByText('Continue', { exact: true }).click();
    await english.locator('.design-card').waitFor();
    await capture(english, theme + '-summary-en');
    await english.close();
  }
  for (const [width, goal] of [[390, 'Mới có ý tưởng thôi'], [820, 'App hoặc cửa hàng online'],
    [1152, 'Máy chủ để tự cài phần mềm']]) {
    const other = await open(width, 'dark');
    await other.getByRole('button', { name: goal, exact: true }).click();
    await other.locator('.survey:not(.chat-empty)').waitFor();
    if (width === 1152) {
      await other.getByText('Hơi phiền', { exact: true }).click();
      await other.getByText('Nhật Bản', { exact: true }).click();
      await other.getByText('Vài chục', { exact: true }).waitFor();
    }
    await capture(other, 'responsive-' + width);
    await other.close();
  }
  const mobile = await open(390, 'light', 'en');
  await capture(mobile, 'mobile-start-en');
  await mobile.getByRole('button', { name: "Skip, I'll type" }).click();
  assert.equal(await mobile.locator('.survey').count(), 0);
  await mobile.locator('#message').fill('Create a private S3 bucket in Tokyo');
  await mobile.locator('#message').press('Enter');
  await mobile.locator('.design-card').waitFor();
  await capture(mobile, 'mobile-summary-en');
  await mobile.close();
});
