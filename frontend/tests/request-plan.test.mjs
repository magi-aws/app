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

test('LLMOps respects a withdrawn choice after reload and asks before changing Region', async t => {
  const fixture = await startBrowserFixture();
  t.after(() => fixture.close());
  const page = await fixture.browser.newPage({ locale: 'vi' });
  page.setDefaultTimeout(12000);
  await page.goto(fixture.baseURL);
  const input = page.locator('.survey input').first();
  await input.fill('Mình cần LLMOps');
  await input.press('Enter');
  await page.getByText(/Bạn dùng model có sẵn hay/).waitFor();
  const thought = page.locator('.thought').first();
  assert.equal(await thought.locator('dl').isVisible(), false);
  await thought.getByText('Cách mình chọn').click();
  const rows = await thought.locator('dl').innerText();
  assert.match(rows, /Hiểu là\s+Đánh giá model/);
  assert.match(rows, /Region: N\. Virginia\s*Tạm chọn/);
  assert.match(rows, /So phương án[\s\S]*Amazon Bedrock[\s\S]*Amazon SageMaker AI/);
  assert.match(rows, /Còn thiếu\s+Nguồn model/);
  const composer = page.locator('#message');
  await composer.fill('Bạn chọn giúp mình');
  await composer.press('Enter');
  await page.locator('.design-card').waitFor();
  await page.reload();
  await page.locator('.design-card').waitFor();
  await composer.fill('Khoan, đừng tự chọn');
  await composer.press('Enter');
  await page.getByText('Mình sẽ để bạn chọn.').waitFor();
  assert.equal(await page.locator('.design-card').count(), 0);

  const tokyo = await fixture.browser.newPage({ locale: 'en' });
  await tokyo.goto(fixture.baseURL);
  const idea = tokyo.locator('.survey input').first();
  await idea.fill('Build LLMOps with a ready model in Tokyo');
  await idea.press('Enter');
  await tokyo.getByText(/only available in N. Virginia/).waitFor({ timeout: 12000 });
  assert.equal(await tokyo.locator('.design-card').count(), 0);
});
