import assert from 'node:assert/strict';
import { test } from 'node:test';
import { startBrowserFixture } from './support/browser-fixture.mjs';

test('a read-only website goes from onboarding to diagram, code, checks and settings', async t => {
  const fixture = await startBrowserFixture();
  t.after(() => fixture.close());
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 900 }, locale: 'vi' });
  page.setDefaultTimeout(12000);
  const button = name => page.getByRole('button', { name, exact: true });
  const shot = async name => {
    if (process.env.S1_EVIDENCE) {
      await page.waitForTimeout(1200);
      await page.screenshot({ path: `${process.env.S1_EVIDENCE}/${name}.png` });
    }
  };
  await page.goto(fixture.baseURL);
  await button('Trang web giới thiệu').click();
  await page.getByText('Xem thông tin', { exact: true }).click();
  await page.getByText('Nhật Bản', { exact: true }).click();
  await button('Gửi câu trả lời').click();
  await page.getByRole('heading', { name: 'Amazon CloudFront + Amazon S3 · Tokyo' }).waitFor();
  assert.ok(await button('CloudFormation').isDisabled().catch(() => page.locator('.design-format button').nth(1).isDisabled()));
  await shot('card');
  await button('Tạo code').click();
  await page.locator('.result[data-status=SUCCEEDED]').waitFor({ state: 'attached' });
  await button('Mở trang bằng địa chỉ nào?').waitFor();
  assert.equal(await button('Đưa trang của mình lên thế nào?').count(), 0);
  await shot('diagram');
  await page.getByText('Chọn thành phần').first().click();
  assert.equal(await page.getByText('visitor · visitor').count(), 0);
  await page.getByText('Amazon CloudFront · app').last().click();
  await page.getByText('Nén file cho nhẹ').waitFor();
  await shot('inspect');
  for (const name of ['Tự chuyển khách sang HTTPS', 'Nén file cho nhẹ']) {
    assert.equal(await page.locator('.resource-fields div').filter({ hasText: name }).locator('dd').first().innerText(), 'Đã bật');
  }
  await page.locator('.resource-card[aria-current=true] .configure').click();
  assert.equal(await page.locator('.edit-fields div').filter({ hasText: 'Trang đang bật' }).locator('dd').first().innerText(), 'Đã bật');
  await page.locator('[data-setting=default_root_object] input').fill('start.html');
  await page.locator('.review-code summary').click();
  assert.match(await page.locator('.review-code').innerText(), /start.html/);
  await page.locator('.edit-bar .secondary').click();
  await page.locator('.resource-inspector > .tabs').getByText('Source code').click();
  for (const name of ['aws_cloudfront_distribution.app', 'aws_cloudfront_origin_access_control.app']) {
    await page.getByLabel(name, { exact: true }).filter({ hasText: 'aws_cloudfront_origin_access_control' }).waitFor();
  }
  await shot('code');
  await button('Kiểm tra').click();
  await page.getByText('Chỉ CloudFront của bạn đọc được kho file').waitFor();
  await shot('checks');
  await button('Chi phí tháng').click();
  await shot('cost');
});
