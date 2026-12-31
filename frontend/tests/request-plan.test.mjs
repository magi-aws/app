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
  await input.fill('Mình cần LLMOps');
  await input.press('Enter');
  await page.getByText('Dùng model có sẵn trên Amazon Bedrock').click();
  await page.getByText(/Chỉ có Terraform/).waitFor();
  await page.getByRole('button', { name: 'Tạo code' }).click();
  await page.getByText(/Bạn cần thay mã đánh giá mẫu/).waitFor();
  assert.equal(await page.locator('.output-format select').count(), 0);

  // Clicking a line lights it up and names the role behind it. Clicking elsewhere clears it.
  const frame = page.frameLocator('.drawio-frame'), card = frame.locator('.role-card');
  for (const name of ['AWS Lambda', 'Amazon Bedrock']) await frame.getByText(name, { exact: true }).waitFor();
  await page.getByRole('button', { name: 'Fit', exact: true }).click();
  const middle = async name => { const box = await frame.getByText(name, { exact: true }).boundingBox(); return [box.x + box.width / 2, box.y]; };
  const [x1, label] = await middle('AWS Lambda'), [x2] = await middle('Amazon Bedrock');
  const scale = (x2 - x1) / 220, y = label - 39 * scale;  // The icons stand 220 apart in the drawing.
  await page.mouse.click((x1 + x2) / 2, y);
  await card.getByText('IAM role: function').waitFor();
  assert.deepEqual(await card.locator('code').allTextContents(), ['bedrock:InvokeModel']);
  assert.equal(await frame.locator('.dimmed').count() > 0, true);
  if (process.env.ROLE_SHOT) await page.screenshot({ path: process.env.ROLE_SHOT });
  await page.mouse.click((x1 + x2) / 2, y + 60 * scale);
  await card.waitFor({ state: 'hidden' });
  assert.equal(await frame.locator('.dimmed').count(), 0);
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

test('a full MLOps pipeline trains and deploys, and a finished design can switch model source', async t => {
  const fixture = await startBrowserFixture();
  t.after(() => fixture.close());
  const page = await fixture.browser.newPage({ locale: 'en' });
  page.setDefaultTimeout(20000);
  await page.goto(fixture.baseURL);
  const input = page.locator('.survey input').first();
  await input.fill('MLOPS full pipeline data → deploy');
  await input.press('Enter');
  await page.getByText(/prepare data, train, evaluate, approve and deploy/).waitFor();
  const composer = page.locator('#message');
  const create = page.getByRole('button', { name: 'Create the code' });
  const code = page.locator('.source code');
  const send = async text => { await composer.fill(text); await composer.press('Enter'); };
  const build = async has => {
    await create.click();
    await page.getByRole('button', { name: 'Source code', exact: true }).click();
    await code.filter({ hasText: has }).waitFor();
  };
  await build('aws_sagemaker_pipeline');
  await send('use Bedrock');
  await build('aws_bedrock_foundation_model');
  await send('oke');
  await page.getByText(/say “use SageMaker”/).waitFor();
  await send('i want to change to usge sage maker');
  await build('aws_sagemaker_pipeline');
  assert.equal(await page.getByText(/keeping the original goal|Undecided/).count(), 0);
});
