import assert from 'node:assert/strict';
import { test } from 'node:test';
import { startBrowserFixture } from './support/browser-fixture.mjs';

test('chat follows the request across opposite UI locales', async t => {
  const fixture = await startBrowserFixture();
  t.after(() => fixture.close());
  for (const vi of [true, false]) {
    const page = await fixture.browser.newPage({ locale: vi ? 'en' : 'vi' });
    page.setDefaultTimeout(10000);
    await page.goto(fixture.baseURL);
    const input = page.locator('.survey input').first();
    await input.fill(vi ? 'Toi muon tao mot ung dung' : 'I want to build an app');
    await input.press('Enter');
    const form = page.locator('.app-questions');
    assert.equal(await form.locator('input[type=text]').getAttribute('placeholder'),
      vi ? 'Viết câu trả lời của bạn' : 'Write your answer');
    assert.equal(await form.locator('button').innerText(), vi ? 'Đúng rồi, tiếp tục' : 'Looks right, continue');
    await page.close();
  }
});

test('LLMOps choice generates the confirmed package and explains its limits', async t => {
  const fixture = await startBrowserFixture();
  t.after(() => fixture.close());
  const page = await fixture.browser.newPage({ locale: 'en' });
  page.setDefaultTimeout(15000);
  await page.goto(fixture.baseURL);
  const input = page.locator('.survey input').first();
  await input.fill('toi muon tao ha tang 1 pipeline end to end de lam llmops');
  await input.press('Enter');
  await page.getByText('Dùng model có sẵn trên Amazon Bedrock').click();
  await page.getByText(/Chỉ có Terraform/).waitFor();
  await page.getByRole('button', { name: 'Tạo code' }).click();
  await page.getByText(/Bạn cần thay mã đánh giá mẫu/).waitFor();
  assert.equal(await page.locator('.output-format select').count(), 0);
  await page.getByRole('button', { name: 'Monthly cost', exact: true }).click();
  await page.getByText(/depends on usage/).first().waitFor();
});
