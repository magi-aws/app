import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { pickPreference, startBrowserFixture } from './support/browser-fixture.mjs';
let fixture;
before(async () => { fixture = await startBrowserFixture(); });
after(async () => { await fixture?.close(); });

test('generated code is automatically versioned and real Git diffs remain English in Vietnamese UI', { timeout: 60_000 }, async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 1000 } });
  try {
    await page.goto(fixture.baseURL);
    await page.locator('.survey .delegate').click();
    const input = page.getByRole('textbox', { name: 'Write a message' });
    await input.fill('Create a private S3 bucket with versioning in Tokyo.');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await page.getByRole('button', { name: /^(Create the code|Tạo code)$/ }).click();
    await page.locator('.result[data-status=SUCCEEDED]').waitFor();
    await page.getByRole('navigation', { name: 'Workspace views' }).getByRole('button', { name: 'Source code', exact: true }).click();
    await page.getByRole('button', { name: 'Version history', exact: true }).click();
    const versions = page.getByRole('combobox', { name: 'Code version', exact: true });
    await versions.waitFor();
    assert.equal(await versions.locator('option').count(), 1);
    await input.fill('Create a private S3 bucket with versioning in Singapore.');
    // The previous run can still display SUCCEEDED until the next message returns.
    const sent = page.waitForResponse(response => response.request().method() === 'POST'
      && new URL(response.url()).pathname.endsWith('/messages'));
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    assert.ok((await sent).ok());
    await page.getByRole('button', { name: /^(Create the code|Tạo code)$/ }).click();
    await page.locator('.result[data-status=SUCCEEDED]').waitFor();
    // A newly generated run opens its own output panel.
    await page.getByRole('navigation', { name: 'Workspace views' }).getByRole('button', { name: 'Source code', exact: true }).click();
    await page.getByRole('button', { name: 'Version history', exact: true }).click();
    await versions.locator('option').nth(1).waitFor({ state: 'attached' });
    assert.equal(await versions.locator('option').count(), 2);
    const diff = page.getByLabel('Generated Terraform diff', { exact: true });
    await diff.getByText('-  region = "ap-northeast-1"', { exact: false }).waitFor();
    assert.match(await diff.innerText(), /ap-southeast-1/);
    const original = await diff.innerText();
    await pickPreference(page.getByRole('group', { name: 'Interface language' }), 'vi');
    assert.equal(await page.getByLabel('Thay đổi trong code Terraform', { exact: true }).innerText(), original);
    await page.getByRole('button', { name: 'Nguồn', exact: true }).click();
    const source = page.getByLabel('Mã Terraform đã lưu', { exact: true });
    await source.waitFor();
    assert.match(await source.innerText(), /resource "aws_s3_bucket"/);
    await page.setViewportSize({ width: 320, height: 700 });
    await page.getByRole('navigation', { name: 'Các khung làm việc' }).getByRole('button', { name: 'Kết quả', exact: true }).click();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 320);
  } finally { await page.close(); }
});

test('open history follows new versions until the user chooses a comparison', async () => {
  const page = await fixture.browser.newPage();
  try {
    await page.goto(fixture.baseURL);
    await page.locator('.survey .delegate').click();
    const version = page.getByLabel('Code version', { exact: true });
    const base = page.getByLabel('Compare code version', { exact: true });
    const options = version.locator('option');
    const generate = async (city) => {
      await page.getByRole('textbox', { name: 'Write a message' }).fill(`Create a private S3 bucket with versioning in ${city}.`);
      await page.getByRole('button', { name: 'Send', exact: true }).click();
      await page.getByRole('button', { name: /^(Create the code|Tạo code)$/ }).click();
    };
    await generate('Tokyo');
    await page.locator('.result[data-status=SUCCEEDED]').waitFor();
    await page.getByRole('button', { name: 'Source code', exact: true }).click();
    await page.getByRole('button', { name: 'Version history', exact: true }).click();
    await version.waitFor();
    const first = await version.inputValue();
    const single = await page.locator('.code-history').innerText();
    await generate('Singapore');
    await options.nth(1).waitFor({ state: 'attached' });
    const second = await options.first().getAttribute('value');
    assert.deepEqual([await version.inputValue(), await base.inputValue()], [second, first]);
    assert.match(single, /Only one version is available. There is nothing to compare yet./);
    await page.locator('.code-diff .diff-added').filter({ hasText: 'ap-southeast-1' }).waitFor();
    await version.selectOption(first);
    await base.selectOption(second);
    await generate('Frankfurt');
    await options.nth(2).waitFor({ state: 'attached' });
    assert.deepEqual([await version.inputValue(), await base.inputValue()], [first, second]);
    await page.locator('.code-diff .diff-added').filter({ hasText: 'ap-northeast-1' }).waitFor();
  } finally { await page.close(); }
});
