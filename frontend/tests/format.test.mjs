import assert from 'node:assert/strict';
import { test } from 'node:test';
import { startBrowserFixture } from './support/browser-fixture.mjs';

test('the chosen output follows edits, copy and version comparisons without another generation', async () => {
  const fixture = await startBrowserFixture();
  try {
    const page = await fixture.browser.newPage({ permissions: ['clipboard-read', 'clipboard-write'] });
    page.setDefaultTimeout(15000);
    const button = name => page.getByRole('button', { name, exact: true });
    const format = page.getByRole('combobox', { name: 'Format', exact: true });
    const send = async text => {
      await page.locator('#message').fill(text);
      await button('Send').click();
    };
    await page.goto(fixture.baseURL);
    await page.locator('.survey .delegate').click();
    await send('Create a private S3 bucket in Tokyo.');
    await page.getByRole('button', { name: /^(Create the code|Tạo code)$/ }).click();
    await page.locator('.result[data-status=SUCCEEDED]').waitFor();
    await button('IaC').click();
    assert.equal(await format.inputValue(), 'Terraform');
    const posts = [];
    page.on('request', request => { if (request.method() === 'POST') posts.push(request.url()); });
    await send('xuất CloudFormation');
    await page.locator('.source:visible').filter({ hasText: 'AWS::S3::Bucket' }).waitFor();
    assert.equal(await format.inputValue(), 'CloudFormation');
    const template = await page.locator('.source:visible code').textContent();
    assert.ok(await page.locator('.source:visible .keyword').filter({ hasText: 'Resources' }).count());
    await button('Copy').click();
    await page.getByText('CloudFormation copied.').waitFor();
    assert.equal(await page.evaluate(() => navigator.clipboard.readText()), template);
    await format.press('Home');
    await page.locator('[popovertarget=downloads]').click();
    await page.getByRole('link', { name: 'Download Terraform ZIP' }).waitFor();
    await send('give me CloudFormation');
    await page.locator('[popovertarget=downloads]').click();
    await page.getByRole('link', { name: 'Download CloudFormation ZIP' }).waitFor();
    assert.deepEqual(posts, []);
    await page.reload();
    await button('IaC').click();
    assert.equal(await format.inputValue(), 'CloudFormation');
    await button('Architecture').click();
    const select = page.getByRole('combobox', { name: 'Select resource' });
    await select.press('End');
    await select.press('Enter');
    await page.getByRole('switch', { name: /versioning/ }).press('Space');
    await page.locator('.edit-bar .primary').click();
    await page.locator('.edit-dialog pre').filter({ hasText: 'VersioningConfiguration' }).waitFor();
    await page.locator('.edit-dialog .primary').click();
    await page.getByText('Applied — Keep earlier copies (versioning): on.').waitFor();
    await button('IaC').click();
    await page.locator('.source:visible').filter({ hasText: 'VersioningConfiguration' }).waitFor();
    await button('Version history').click();
    const diff = page.getByLabel('Generated CloudFormation diff');
    await diff.waitFor();
    assert.match(await diff.innerText(), /VersioningConfiguration/);
    assert.doesNotMatch(await diff.innerText(), /main.tf|aws_s3_bucket/);
    await format.selectOption('Terraform');
    const terraform = page.getByLabel('Generated Terraform diff');
    await terraform.waitFor();
    assert.match(await terraform.innerText(), /aws_s3_bucket_versioning/);
    assert.doesNotMatch(await terraform.innerText(), /template.yaml/);
  } finally { await fixture.close(); }
});

test('AWS names stay untranslated in the Vietnamese wording', async () => {
  const { readFile } = await import('node:fs/promises');
  const source = await readFile(new URL('../src/locales/vi.ts', import.meta.url), 'utf8');
  const translated = /máy chủ ảo \(|mạng riêng \(|mạng con|cổng (?:ra )?internet|bộ lọc kết nối|nhóm bảo mật|bảng định tuyến|kho tệp/i;
  assert.deepEqual(source.split('\n').filter(line => translated.test(line)), []);
});
