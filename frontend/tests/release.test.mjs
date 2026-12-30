import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { startBrowserFixture } from './support/browser-fixture.mjs';

// Read the downloaded archive without extracting paths or requiring another npm dependency.
function readBundle(python, path) {
  return JSON.parse(execFileSync(python, ['-c', `
import json, sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as bundle:
    print(json.dumps({name: bundle.read(name).decode("utf-8") for name in
                      ("main.tf", "graph.json", "check-report.json", "manifest.json", "knowledge.json")
                      if name in bundle.namelist()}))
`, path], { encoding: 'utf8' }));
}

test('the default app exports the verified source from a separate HTTP engine with AWS deployment disabled', async () => {
  const validation = process.env.IAC_TEST_VALIDATION || 'catalog';
  const awsDocs = process.env.IAC_TEST_AWS_DOCS === '1';
  const fixture = await startBrowserFixture({ mode: 'http', validation, awsDocs });
  try {
    const page = await fixture.browser.newPage({ acceptDownloads: true, locale: 'en-US' });
    await page.goto(fixture.baseURL);
    await page.locator('.survey .delegate').click();
    await page.getByRole('textbox', { name: 'Write a message' }).fill('Tạo S3 private ở Tokyo, bật versioning.');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await page.getByRole('button', { name: /^(Create the code|Tạo code)$/ }).click();
    await page.locator('.result[data-status=SUCCEEDED]').waitFor({ timeout: 90_000 });
    await page.getByRole('button', { name: 'Source code', exact: true }).click();
    const source = await page.getByRole('region', { name: 'Terraform source' }).locator('pre code').textContent();
    assert.match(source, /resource "aws_s3_bucket_versioning"/);
    assert.match(source, /region\s*=\s*"ap-northeast-1"/);
    const panel = page.getByRole('region', { name: 'AWS deployment' });
    await panel.getByText('AWS deployment is disabled on the connected engine.').waitFor();
    assert.equal(await panel.locator('form').count(), 0);

    const download = page.waitForEvent('download');
    await page.locator('[popovertarget=downloads]').click();
    await page.getByRole('link', { name: 'Download Terraform ZIP' }).click();
    const files = readBundle(fixture.python, await (await download).path());
    const manifest = JSON.parse(files['manifest.json']);
    const report = JSON.parse(files['check-report.json']);
    assert.equal(files['main.tf'], source);
    assert.equal(manifest.profile, validation);
    assert.equal(report.profile, validation);
    for (const name of ['main.tf', 'graph.json', 'check-report.json']) {
      assert.equal(createHash('sha256').update(files[name]).digest('hex'), manifest.artifacts[name].sha256, name);
    }
    if (awsDocs) {
      const knowledge = JSON.parse(files['knowledge.json']);
      assert.deepEqual(knowledge.errors, []);
      assert.deepEqual(knowledge.sources.map(row => row.source), ['aws-knowledge']);
      assert.match(knowledge.sources[0].text, /s3/i);
      assert.equal(knowledge.sources[0].trust, 'reference_data_only');
      assert.equal(createHash('sha256').update(files['knowledge.json']).digest('hex'),
        manifest.artifacts['knowledge.json'].sha256);
    } else {
      assert.equal(files['knowledge.json'], undefined);
    }
    assert.equal(manifest.candidate_sha256, manifest.artifacts['main.tf'].sha256);
    assert.equal(report.candidate_sha256, manifest.candidate_sha256);
    assert.equal(JSON.parse(files['graph.json']).candidate_sha256, manifest.candidate_sha256);
    for (const id of ['terraform.init', 'terraform.validate']) {
      const check = report.checks.find(item => item.id === id);
      assert.equal(check.required, validation === 'terraform', id);
      assert.equal(check.status, validation === 'terraform' ? 'PASS' : 'SKIPPED', id);
    }
    // Old demo bookmarks must still open the real workspace in a release build.
    await page.goto(fixture.baseURL + '/?demo=console');
    await page.locator('[popovertarget=downloads]').click();
    await page.getByRole('link', { name: 'Download Terraform ZIP' }).waitFor();
  } finally { await fixture.close(); }
});
