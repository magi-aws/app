import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { startBrowserFixture } from './support/browser-fixture.mjs';

let fixture;
before(async () => { fixture = await startBrowserFixture(); });
after(async () => { await fixture?.close(); });

test('keyboard edits preview before changing the conversation and code history', async () => {
  const page = await fixture.browser.newPage();
  try {
    page.setDefaultTimeout(10000);
    await page.goto(fixture.baseURL);
    await page.locator('.survey .delegate').click();
    await page.getByRole('textbox', { name: 'Write a message' }).fill('Create a private S3 bucket in Tokyo.');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await page.getByRole('button', { name: /^(Create the code|Tạo code)$/ }).click();
    await page.locator('.result[data-status=SUCCEEDED]').waitFor();
    const select = page.getByRole('combobox', { name: 'Select resource' });
    await select.press('End');
    await select.press('Enter');
    await page.locator('.resource-card[aria-current=true] .configure').press('Enter');
    const bucket = page.getByPlaceholder('Automatic name');
    assert.equal(await bucket.inputValue(), '');
    await bucket.fill('demo-bucket');
    await bucket.clear();
    assert.equal(await page.locator('.edit-bar').count(), 0);
    const toggle = page.getByRole('switch', { name: /versioning/ });
    await toggle.press('Space');
    await page.locator('.review-code > summary').press('Enter');
    const dialog = page.locator('.edit-bar');
    await dialog.locator('pre').waitFor();
    assert.match(await dialog.innerText(), /aws_s3_bucket_versioning/);
    await dialog.locator('.primary').press('Enter');
    await page.getByText('Keep earlier copies (versioning): off → on').waitFor();
    await page.getByRole('button', { name: 'Source code', exact: true }).click();
    await page.getByRole('button', { name: 'Version history', exact: true }).click();
    await page.getByLabel('Code version', { exact: true }).locator('option').nth(1).waitFor({state: 'attached'});
  } finally { await page.close(); }
});

test('attached questions stay in chat, a requested change gets a preview', async () => {
  const page = await fixture.browser.newPage();
  try {
    page.setDefaultTimeout(12000);
    await page.goto(fixture.baseURL);
    await page.locator('.survey .delegate').click();
    const send = async text => {
      await page.getByRole('textbox', { name: 'Write a message' }).fill(text);
      await page.getByRole('button', { name: 'Send', exact: true }).click();
    };
    await send('Create a private S3 bucket in Tokyo.');
    await page.getByRole('button', { name: /^(Create the code|Tạo code)$/ }).click();
    await page.frameLocator('.drawio-frame').getByText('Amazon S3', { exact: true }).click();
    for (const text of ['What is versioning?', 'Enable versioning']) {
      await page.locator('.resource-card[aria-current=true] .resource-actions > button, .resource-inspector-head .resource-actions > button').click();
      await page.getByRole('button', { name: 'Ask about this', exact: true }).click();
      const response = page.waitForResponse(r => r.url().endsWith('/messages'));
      await send(text);
      const result = await (await response).json();
      assert.equal(!!result.proposal, text.startsWith('Enable'));
    }
    await page.locator('.review-code > summary').click();
    await page.locator('.edit-bar pre').waitFor();
    assert.match(await page.locator('.edit-bar').innerText(), /aws_s3_bucket_versioning/);
  } finally { await page.close(); }
});

test('unattached chat changes preview the accepted bucket without applying', async () => {
  const page = await fixture.browser.newPage();
  try {
    page.setDefaultTimeout(12000);
    await page.goto(fixture.baseURL);
    await page.locator('.survey .delegate').click();
    const send = async text => {
      const input = page.locator('textarea').first();
      await input.fill(text);
      await input.press('Enter');
    };
    await send('Create a private S3 bucket in Singapore.');
    await page.getByRole('button', { name: /^(Create the code|Tạo code)$/ }).click();
    await page.locator('.result[data-status=SUCCEEDED]').waitFor();
    await send('Change to Tokyo');
    await page.locator('.review-code > summary').click();
    const diff = page.locator('.edit-bar pre');
    await diff.waitFor();
    assert.match(await diff.innerText(), /ap-northeast-1/);
    assert.match(await diff.innerText(), /ap-southeast-1/);
  } finally { await page.close(); }
});
