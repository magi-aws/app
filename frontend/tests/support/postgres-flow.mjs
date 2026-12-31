import assert from 'node:assert/strict';
import { test } from 'node:test';
import { startBrowserFixture } from './browser-fixture.mjs';

test('PostgreSQL workspace, component changes, usage, Git history and admin activity', async () => {
  const fixture = await startBrowserFixture({ mode: 'http', postgres: true });
  try {
    const page = await fixture.browser.newPage();
    page.setDefaultTimeout(12000);
    const button = name => page.getByRole('button', { name, exact: true });
    await page.goto(fixture.baseURL);
    await page.locator('.survey .delegate').click();
    await page.getByRole('textbox', { name: 'Write a message' }).fill('Create a private S3 bucket in Tokyo.');
    await button('Send').click();
    await page.getByRole('button', { name: /^(Create the code|Tạo code)$/ }).click();
    await page.locator('.result[data-status=SUCCEEDED]').waitFor();
    const select = page.getByRole('combobox', { name: 'Select resource' });
    await select.press('End');
    await select.press('Enter');
    await page.locator('.resource-card[aria-current=true] .configure').press('Enter');
    await page.getByRole('switch', { name: /versioning/ }).click();
    await page.locator('.review-code > summary').click();
    await page.locator('.edit-bar pre').waitFor();
    await page.locator('.edit-bar .primary').click();
    await page.getByText('Keep earlier copies (versioning): off → on').waitFor();
    await button('Monthly cost').click();
    await page.getByRole('button', { name: /^Edit usage: aws_s3_bucket/ }).click();
    await page.getByLabel('Average S3 Standard storage GiB per bucket').fill('500');
    await button('Save and recalculate').click();
    await page.getByText('500 GB per month', { exact: true }).waitFor();
    await page.reload();
    await button('Source code').click();
    await button('Version history').click();
    await page.getByLabel('Code version', { exact: true }).locator('option').nth(1).waitFor({ state: 'attached' });
    await page.goto(fixture.adminURL + '/#/activity');
    await page.locator('.activity-row').first().click();
    await page.locator('.activity-detail').waitFor();
    const data = await (await page.request.get(fixture.adminURL + '/api/v1/operations')).json();
    assert.equal(data.app.storage, 'PostgreSQL');
    assert.equal(data.engine.report.storage, 'postgresql');
    assert.ok(data.events.some(event => event.action === 'generate' && event.run_id));
  } finally { await fixture.close(); }
});
