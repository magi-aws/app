import assert from 'node:assert/strict';
import { test } from 'node:test';
import { startBrowserFixture } from './support/browser-fixture.mjs';

test('survey can be skipped, resumed, revised and confirmed by keyboard', async t => {
  const fixture = await startBrowserFixture();
  t.after(() => fixture.close());
  async function open(width, colorScheme, locale = 'vi') {
    const page = await fixture.browser.newPage({ viewport: { width, height: 900 }, locale, colorScheme });
    if (colorScheme === 'dark') await page.addInitScript(() => window === window.top && localStorage.setItem('magi.theme', 'dark'));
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
    assert.equal(await page.getByText('Sau này đổi được.').count(), 0);
    await shot('start');
    await page.keyboard.press('ArrowDown');
    assert.equal(await page.evaluate(() => document.activeElement.tagName), 'BUTTON');
    await page.keyboard.press('3');
    await option('Nhóm hoặc đồng nghiệp').waitFor();
    await shot('files');
    await option('Nhóm hoặc đồng nghiệp').click();
    await page.reload();
    await page.getByRole('radio', { name: 'Nhóm hoặc đồng nghiệp' }).waitFor();
    assert.ok(await page.getByRole('radio', { name: 'Nhóm hoặc đồng nghiệp' }).isChecked());
    await button('Gửi câu trả lời').click();
    assert.equal(await page.evaluate(() => document.activeElement.id), 'survey-recovery');
    await option('Có, cần lấy lại được').click();
    await option('Nhật Bản').click();
    await button('Gửi câu trả lời').click();
    await button('Tạo code').waitFor();
    await page.reload();
    await button('Tạo code').waitFor();
    assert.equal(await page.locator('.design-card details[open]').count(), 0);
    assert.equal(await page.getByText(/Chỉ tạo code và sơ đồ để xem/).count(), 0);
    if (theme === 'dark') {
      const colors = element => {
        const style = getComputedStyle(element);
        return [style.backgroundColor, style.color, style.boxShadow];
      };
      assert.deepEqual(await button('Tạo code').evaluate(colors), ['rgb(236, 236, 236)', 'rgb(27, 27, 27)', 'none']);
      for (const selector of ['.user-turn .turn-content', '.new-run', '.recent-run[aria-current]']) {
        assert.deepEqual((await page.locator(selector).first().evaluate(colors)).slice(0, 2), ['rgb(51, 51, 51)', 'rgb(236, 236, 236)']);
      }
    }
    await shot('summary');
    await page.locator('.design-card summary').click();
    await shot('details');
    await button('Sửa').click();
    assert.ok(await page.getByRole('radio', { name: 'Nhóm hoặc đồng nghiệp' }).isChecked());
    await option('Không cần').click();
    await button('Gửi câu trả lời').click();
    await button('Tạo code').waitFor();
    await page.locator('.design-card summary').click();
    assert.match(await page.locator('.design-card').innerText(), /Tokyo.*Không giữ bản cũ/s);
    await button('CloudFormation').click();
    await button('Tạo code').press('Enter');
    await page.locator('.result[data-status=SUCCEEDED]').waitFor({ state: 'attached' });
    await button('Source code').click();
    await page.locator('.source:visible').filter({ hasText: 'AWS::S3::Bucket' }).waitFor();
    await shot('cloudformation');
    await page.locator('.new-run').click();
    await button('Mình chưa chắc').click();
    await shot('idea');
    await button('Quay lại').click();
    await button('Server riêng').click();
    await shot('server');
    await button('Quay lại').click();
    await button('Web hoặc app có chức năng').click();
    await shot('visitors');
    assert.equal(await page.locator('input[name=needs]').count(), 0);
    await option('Bán hàng').click();
    assert.equal(await page.locator('input[name=kind]').count(), 4);
    await button('Đúng rồi, tiếp tục').click();
    await page.locator('.app-edit summary').click();
    assert.equal(await page.locator('input[name=recovery]').count(), 0);
    assert.ok(await page.getByRole('checkbox', { name: /Đăng nhập/ }).isChecked());
    await shot('dependent');
    await option('Nhật Bản').click();
    await page.getByRole('radio', { name: /Chờ sửa được, tiết kiệm hơn/ }).check();
    assert.ok(await page.locator('input[name=visitors]').nth(1).isChecked());
    await option('Chưa viết').click();
    await button('Đúng rồi, tiếp tục').click();
    await page.getByText(/chưa có HTTPS/).first().waitFor();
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
    await english.getByText('Submit answers', { exact: true }).click();
    await english.locator('.design-card').waitFor();
    await capture(english, theme + '-summary-en');
    await english.close();
  }
  for (const [width, goal] of [[390, 'Mình chưa chắc'], [820, 'Web hoặc app có chức năng'],
    [1152, 'Server riêng']]) {
    const other = await open(width, 'dark');
    await other.getByRole('button', { name: goal, exact: true }).click();
    await other.locator('.survey:not(.chat-empty)').waitFor();
    if (width === 1152) {
      assert.equal(await other.locator('input[name=recovery]').count(), 0);
      await other.getByText('Nhật Bản', { exact: true }).click();
      assert.equal(await other.locator('input[name=reach]').count(), 3);
      assert.equal(await other.locator('#survey-traffic').locator('xpath=../..').getByText(/^Chưa/).count(), 1);
      await other.getByText('Chưa rõ', { exact: true }).click();
      await other.getByText('Vài chục người', { exact: true }).click();
      await other.getByText('Gửi câu trả lời', { exact: true }).click();
      await other.locator('.design-card').waitFor();
      assert.match(await other.locator('.design-card').textContent(), /Máy cô lập/);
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
