import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { startBrowserFixture } from './support/browser-fixture.mjs';

let fixture;
before(async () => { fixture = await startBrowserFixture(); });
after(async () => { await fixture?.close(); });

async function chat(t, text, dark = false) {
  const page = await fixture.browser.newPage({ viewport: { width: 390, height: 844 }, colorScheme: dark ? 'dark' : 'light' });
  t.after(() => page.close());
  page.setDefaultTimeout(10000);
  await page.goto(fixture.baseURL);
  await page.locator('.survey .delegate').click();
  const send = async value => {
    const input = page.locator('textarea').first();
    await input.fill(value);
    await input.press('Enter');
  };
  await send(text);
  const options = page.getByLabel(text.startsWith('Create') ? 'Suggested answers' : 'Câu trả lời gợi ý');
  await options.waitFor();
  assert.equal(await options.locator('.default-badge').count(), 0);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
  return { page, send, options };
}

async function capture(page, name) {
  if (process.env.N1_EVIDENCE) {
    await page.waitForTimeout(400);
    await page.screenshot({ path: process.env.N1_EVIDENCE + '/' + name + '.png' });
  }
}

async function result(page, text) {
  await page.getByRole('button', { name: /^(Create the code|Tạo code)$/ }).click();
  await page.getByText(text, { exact: false }).last().waitFor({ state: 'attached' });
  await page.getByRole('button', { name: 'Conversation', exact: true }).click();
  const summary = page.locator('.choices summary').last();
  assert.equal(await summary.locator('..').getAttribute('open'), null);
  await summary.press('Enter');
  await page.getByText(text, { exact: false }).last().scrollIntoViewIfNeeded();
}

test('choose one and then remaining website defaults by keyboard in Vietnamese', async t => {
  const { page, options } = await chat(t, 'mình muốn làm web giới thiệu công ty chạy trên máy chủ', true);
  await capture(page, 'website-vi');
  const defaults = options.getByRole('radio', { name: /Chưa biết, chọn giúp mình/ });
  await defaults.first().press('Space');
  await options.getByRole('radio', { name: /t3.micro/ }).waitFor();
  await capture(page, 'size-vi');
  await defaults.nth(1).press('Space');
  await defaults.nth(2).press('Space');
  await options.getByRole('button', { name: 'Gửi câu trả lời' }).press('Enter');
  await result(page, 'Mặc định');
  assert.match(await page.locator('.assistant-turn').last().innerText(), /t3.micro.*ap-southeast-1/s);
  await capture(page, 'completed-vi');
});

test('unknown answer chooses the private S3 region', async t => {
  const { page, send } = await chat(t, 'Tạo S3 riêng tư');
  await send('không biết');
  await result(page, 'Mặc định');
  assert.match(await page.locator('.assistant-turn').last().innerText(), /Mặc định.*ap-southeast-1/s);
  await capture(page, 's3-vi');
});

test('keep explicit region when accepting remaining defaults', async t => {
  const { page, options } = await chat(t, 'Create a server for my company website');
  await options.getByRole('radio', { name: /Tokyo/ }).click();
  await options.getByRole('radio', { name: /t3.micro/ }).waitFor();
  await options.getByRole('radio', { name: /Not sure, choose for me/ }).nth(1).click();
  await options.getByRole('radio', { name: /Not sure, choose for me/ }).nth(2).click();
  await options.getByRole('button', { name: 'Submit answers' }).click();
  await result(page, 'Defaults');
  assert.match(await page.locator('.assistant-turn').last().innerText(), /You chose.*ap-northeast-1.*Defaults.*t3.micro/s);
  await capture(page, 'mixed-en');
});

test('defaults stop at a required image even after a typed default', async t => {
  const { page, options, send } = await chat(t, 'Create a server for my company website using a public Docker image', true);
  await options.getByRole('radio', { name: /Not sure, choose for me/ }).first().click();
  await options.getByRole('radio', { name: /Not sure, choose for me/ }).nth(1).click();
  await options.getByRole('button', { name: 'Submit answers' }).click();
  await page.getByText('What is your public Docker image?', { exact: false }).waitFor();
  await send('default');
  await page.getByText('What is your public Docker image?', { exact: false }).nth(1).waitFor();
  assert.equal(await options.count(), 0);
  await capture(page, 'image-en');
});

test('legacy saved options still accept a region without new controls', async t => {
  const { page } = await chat(t, 'Create private S3 storage');
  await page.route('**/api/v1/conversations/*', async route => {
    const response = await route.fetch();
    const json = await response.json();
    for (const turn of json.messages ?? []) {
      if (turn.kind === 'question') turn.question.options = turn.question.options.map(({ value }) => ({ value, label: value }));
    }
    await route.fulfill({ response, json });
  });
  await page.reload();
  const singapore = page.getByRole('button', { name: 'Singapore', exact: true });
  await singapore.waitFor();
  assert.equal(await page.locator('.default-badge').count(), 0);
  assert.equal(await page.getByRole('button', { name: 'Choose for me' }).count(), 0);
  await capture(page, 'legacy-en');
  await singapore.click();
  await result(page, 'You chose');
});

test('explicit and default Singapore choices generate identical main.tf', async t => {
  const files = [];
  for (const [name, button] of [['default', 'Choose for me'], ['explicit', /Singapore/]]) {
    const { page, options } = await chat(t, 'Create private S3 storage with versioning');
    const source = page.waitForResponse(response => response.url().endsWith('/artifacts/main.tf'));
    await options.getByRole('button', { name: button }).click();
    await page.getByRole('button', { name: /^(Create the code|Tạo code)$/ }).click();
    const response = await source;
    assert.ok(response.ok());
    const body = await response.text();
    assert.match(body, /aws_s3_bucket/);
    assert.match(body, /ap-southeast-1/);
    files.push(body);
    await page.getByRole('button', { name: 'Results', exact: true }).click();
    await page.getByRole('button', { name: 'Source code', exact: true }).click();
    await page.getByRole('region', { name: 'Terraform source' }).waitFor();
    await capture(page, 'terraform-' + name);
  }
  assert.equal(files[0], files[1]);
});

test('visitor need has no default and read-only hosting reaches the ready card', async t => {
  const page = await fixture.browser.newPage({ viewport: { width: 820, height: 900 } });
  t.after(() => page.close());
  page.setDefaultTimeout(10000);
  await page.goto(fixture.baseURL);
  await page.locator('.survey .delegate').click();
  const input = page.locator('textarea').first();
  await input.fill('I need a website in Singapore');
  await input.press('Enter');
  const options = page.getByLabel('Suggested answers');
  await options.waitFor();
  assert.equal(await options.locator('.default-badge, .delegate').count(), 0);
  await options.getByRole('button', { name: 'Only read' }).click();
  await page.getByRole('heading', { name: /Amazon CloudFront \+ Amazon S3/ }).waitFor();
  assert.equal(await page.locator('.result').count(), 0);
});

test('a company website offers an editable read-only design immediately', async t => {
  const page = await fixture.browser.newPage({ viewport: { width: 820, height: 900 } });
  t.after(() => page.close());
  await page.goto(fixture.baseURL);
  await page.locator('.survey .delegate').click();
  await page.fill('#message', 'I need a company website in Singapore');
  await page.press('#message', 'Enter');
  await page.locator('.design-card .evidence').getByText('CloudFront', { exact: true }).waitFor();
  assert.equal(await page.getByLabel('Suggested answers').count(), 0);
  await page.locator('.design-card .delegate').first().click();
  assert.ok(await page.locator('input[name=needs]').first().isChecked());
});
