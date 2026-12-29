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
    await page.getByRole('textbox', { name: 'Message MAGI-AWS' }).fill('Create a private S3 bucket in Tokyo.');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await page.locator('.badge.status-succeeded').waitFor();
    const select = page.getByRole('combobox', { name: 'Select resource' });
    await select.press('End');
    await select.press('Enter');
    const bucket = page.getByPlaceholder('Automatic name');
    assert.equal(await bucket.inputValue(), '');
    await bucket.fill('demo-bucket');
    await bucket.clear();
    assert.equal(await page.locator('.edit-bar').count(), 0);
    const toggle = page.getByRole('switch', { name: /versioning/ });
    await toggle.press('Space');
    await page.locator('.edit-bar .primary').press('Enter');
    const dialog = page.locator('.edit-dialog');
    await dialog.locator('pre').waitFor();
    assert.match(await dialog.innerText(), /aws_s3_bucket_versioning/);
    await dialog.locator('.primary').press('Enter');
    await page.getByText('Applied — Keep earlier copies (versioning): on.').waitFor();
    await page.getByRole('button', { name: 'Terraform', exact: true }).click();
    await page.getByRole('button', { name: 'Version history', exact: true }).click();
    await page.getByLabel('Code version', { exact: true }).locator('option').nth(1).waitFor({state: 'attached'});
  } finally { await page.close(); }
});

test('attached questions stay in chat, a requested change gets a preview', async () => {
  const page = await fixture.browser.newPage();
  try {
    page.setDefaultTimeout(12000);
    await page.goto(fixture.baseURL);
    const send = async text => {
      await page.getByRole('textbox', { name: 'Message MAGI-AWS' }).fill(text);
      await page.getByRole('button', { name: 'Send', exact: true }).click();
    };
    await send('Create a private S3 bucket in Tokyo.');
    await page.frameLocator('.drawio-frame').getByText('Private S3', { exact: true }).click();
    for (const text of ['What is versioning?', 'Enable versioning']) {
      await page.getByRole('button', { name: 'Add to chat', exact: true }).click();
      const response = page.waitForResponse(r => r.url().endsWith('/messages'));
      await send(text);
      const result = await (await response).json();
      assert.equal(!!result.proposal, text.startsWith('Enable'));
    }
    await page.locator('.edit-dialog pre').waitFor();
    assert.match(await page.locator('.edit-dialog').innerText(), /aws_s3_bucket_versioning/);
  } finally { await page.close(); }
});
