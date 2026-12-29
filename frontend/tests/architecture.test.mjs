import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { pathToFileURL, fileURLToPath } from 'node:url';
import { after, before, test } from 'node:test';
import { pick, startBrowserFixture } from './support/browser-fixture.mjs';

const cases = JSON.parse(await readFile(new URL('./fixtures/architecture-cases.json', import.meta.url), 'utf8'));
const stamp = new Date().toISOString().replace(/[:.]/g, '-');
const output = resolve(process.env.IAC_ARCHITECTURE_OUTPUT || fileURLToPath(new URL(`../../.iac-agent/architecture-previews/${stamp}`, import.meta.url)));
const outcomes = [];
let fixture;

before(async () => {
  await mkdir(output, { recursive: true });
  fixture = await startBrowserFixture();
});

async function api(path, body) {
  const response = await fetch(fixture.baseURL + path, body ? {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  } : {});
  assert.ok(response.ok, `${path}: HTTP ${response.status}`);
  return response.json();
}

async function generate(example) {
  let run = await api('/api/v1/runs', { text: example.prompt });
  const deadline = Date.now() + 20_000;
  while (Date.now() < deadline) {
    run = await api(`/api/v1/runs/${run.run_id}`);
    if (run.status === 'SUCCEEDED') return run;
    assert.notEqual(run.status, 'FAILED', JSON.stringify(run.error));
    if (run.status === 'WAITING_FOR_INPUT') {
      const question = run.question_set.questions[0];
      assert.ok(example.answers[question.id], `Unexpected question: ${question.id}`);
      await api(`/api/v1/runs/${run.run_id}/answers`, {
        question_set_id: run.question_set.id, expected_run_version: run.run_version,
        answers: [{ question_id: question.id, value: example.answers[question.id] }],
      });
    }
    await new Promise((done) => setTimeout(done, 20));
  }
  throw Error('Generation timed out');
}

for (const example of cases) test(example.title, { timeout: 60_000 }, async () => {
  const result = { id: example.id, title: example.title, passed: false, expected: example.expected };
  outcomes.push(result);
  const started = performance.now();
  const page = await fixture.browser.newPage({ viewport: { width: 1560, height: 1250 }, reducedMotion: 'reduce' });
  const errors = [], external = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('request', (request) => {
    if (/^https?:/.test(request.url()) && new URL(request.url()).origin !== fixture.baseURL) external.push(request.url());
  });
  const file = (suffix) => `${example.id}-${suffix}`;
  try {
    const run = await generate(example);
    const artifacts = {};
    for (const name of ['main.tf', 'graph.json', 'architecture.drawio', 'manifest.json', 'check-report.json']) {
      const response = await fetch(fixture.baseURL + run.artifacts[name]);
      assert.ok(response.ok);
      artifacts[name] = await response.text();
      await writeFile(join(output, file(name)), artifacts[name]);
    }
    const graph = JSON.parse(artifacts['graph.json']);
    const manifest = JSON.parse(artifacts['manifest.json']);
    const checks = JSON.parse(artifacts['check-report.json']);
    assert.equal(graph.region, example.expected.region);
    assert.deepEqual(graph.nodes.map((node) => node.id).sort(), [...example.expected.nodes].sort());
    assert.equal(graph.candidate_sha256, manifest.candidate_sha256);
    const index = await api(`/api/v1/runs/${run.run_id}/source-index`);
    assert.equal(index.blocks.length, artifacts['main.tf'].split('\n').filter(line => line.startsWith('resource "')).length);
    const lines = artifacts['main.tf'].split('\n');
    for (const node of graph.nodes.filter(n => n.type !== 'internet')) {
      const detail = await api(`/api/v1/runs/${run.run_id}/resources/${node.id}`);
      assert.equal(detail.source_blocks.find(b => b.role === 'primary').address, node.id);
      for (const block of detail.source_blocks) {
        assert.equal(block.sha256, manifest.candidate_sha256);
        assert.equal(block.path, 'main.tf');
        assert.ok(index.blocks.some(b => b.address === block.address && b.node === node.id));
        const slice = Buffer.from(artifacts['main.tf']).subarray(block.start_byte, block.end_byte).toString();
        assert.equal(slice, lines.slice(block.start_line - 1, block.end_line).join('\n'));
        assert.ok(slice.startsWith('resource "' + block.address.replace('.', '" "') + '"'));
      }
    }
    const xmlHash = createHash('sha256').update(artifacts['architecture.drawio']).digest('hex');
    assert.equal(xmlHash, manifest.artifacts['architecture.drawio'].sha256);
    assert.ok(checks.checks.every((check) => !check.required || check.status === 'PASS'));
    for (const literal of example.expected.source_contains) assert.ok(artifacts['main.tf'].includes(literal), literal);
    for (const literal of example.expected.source_excludes) assert.ok(!artifacts['main.tf'].includes(literal), literal);

    await page.addInitScript(({ id, text }) => window === window.top && localStorage.setItem('iac-studio.runs', JSON.stringify({
      active: id, runs: [{ id, prompt: text, status: 'SUCCEEDED' }],
    })), { id: run.run_id, text: example.prompt });
    await page.goto(fixture.baseURL);
    await page.evaluate(() => document.fonts.ready);
    const frame = page.frameLocator('iframe[title="AWS architecture canvas"]');
    await frame.getByText(`AWS Cloud · ${graph.region}`, { exact: true }).waitFor();
    const renderer = await frame.locator('body').evaluate(() => ({
      drawio: typeof GraphViewer === 'function',
      awsShapes: Boolean(mxStencilRegistry.getStencil('mxgraph.aws4.s3')),
    }));
    assert.ok(renderer.drawio && renderer.awsShapes, 'The real Draw.io viewer and AWS shapes must be loaded');
    await page.getByRole('button', { name: 'Fit', exact: true }).click();
    if (example.id === 'public-web-container') {
      await frame.getByText('Internet / clients', { exact: true }).waitFor();
      await frame.getByText('1 · HTTP 80', { exact: true }).waitFor();
      await frame.getByText('2 · SG allows ingress', { exact: true }).waitFor();
      assert.equal(await frame.getByText('Security group', { exact: true }).count(), 0);
      assert.equal(graph.edges.filter((edge) => edge.kind === 'traffic').length, 2);
      // Both the default preview and the image export must retain traffic paths.
      await page.locator('[popovertarget=downloads]').click();
      const downloaded = page.waitForEvent('download');
      await page.getByRole('button', { name: 'Download image SVG', exact: true }).click();
      const source = await readFile(await (await downloaded).path(), 'utf8');
      assert.match(source, /Internet \/ clients/);
      assert.match(source, /SG allows ingress/);
      assert.doesNotMatch(source, /Security group/);
      await frame.getByText('Internet / clients', { exact: true }).click();
      assert.equal(await page.getByRole('complementary', { name: 'Resource details' }).count(), 0);
    } else {
      assert.equal(graph.edges.filter((edge) => edge.kind === 'traffic').length, 0);
    }
    await page.screenshot({ path: join(output, file('workspace.png')) });
    await page.locator('.drawio-frame').screenshot({ path: join(output, file('diagram.png')) });

    // Mouse selection must point to the exact Terraform address, not a label guess.
    if (example.expected.selected.startsWith('aws_security_group.')) {
      await page.getByRole('button', { name: 'Show configuration', exact: true }).click();
    }
    await frame.getByText(example.expected.click_label, { exact: true }).nth(example.expected.click_index || 0).click();
    const inspector = page.getByRole('complementary', { name: 'Resource details' });
    await inspector.locator('header code').getByText(example.expected.selected, { exact: true }).waitFor();
    await inspector.getByText('Loading resource details…', { exact: true }).waitFor({ state: 'hidden' });
    assert.equal(await page.getByLabel('Select resource').evaluate(element => element.value), example.expected.selected);
    assert.ok(await frame.locator('[stroke="#4d8ee8"]').count(), 'The selected Draw.io node must be highlighted');
    if (example.id === 'private-ec2-s3') {
      await page.getByRole('button', { name: 'IaC', exact: true }).click();
      await page.locator('.declaration[aria-label="aws_security_group.app"]').click();
      await inspector.locator('header code').getByText('aws_security_group.app', { exact: true }).waitFor();
      await frame.getByText('Security group', { exact: true }).waitFor();
      await inspector.getByRole('button', { name: 'aws_instance.app', exact: true }).click();
    }
    if (example.id === 'isolated-two-subnets') {
      let release;
      const held = new Promise(resolve => { release = resolve; });
      await page.route('**/resources/aws_subnet.isolated_1', async route => {
        const response = await route.fetch();
        await held;
        await route.fulfill({ response });
      });
      const pending = page.waitForRequest(r => r.url().endsWith('/resources/aws_subnet.isolated_1'));
      await pick(page.getByLabel('Select resource'), 'aws_subnet.isolated_1');
      await pending;
      try {
        await pick(page.getByLabel('Select resource'), example.expected.selected);
        await inspector.locator('input[aria-label="Address range (IPv4 CIDR)"][value="10.20.2.0/24"]').waitFor();
      } finally { release(); }
      await inspector.getByRole('button', { name: 'Code', exact: true }).click();
      const subnet = await inspector.locator('.source').innerText();
      assert.ok(subnet.includes('10.20.2.0/24') && !subnet.includes('10.20.1.0/24'));
      await inspector.getByRole('button', { name: 'Configuration', exact: true }).click();
    }
    if (example.id === 'private-s3-tokyo') {
      await page.context().grantPermissions(['clipboard-read', 'clipboard-write']);
      await inspector.getByRole('button', { name: 'Configuration', exact: true }).press('ArrowRight');
      const version = inspector.locator('.resource-block').filter({ hasText: 'aws_s3_bucket_versioning' });
      await version.getByRole('button', { name: 'Copy' }).click();
      await version.getByText('Copied').waitFor();
      const block = index.blocks.find(b => b.role === 'versioning');
      assert.equal(await page.evaluate(() => navigator.clipboard.readText()), lines.slice(block.start_line - 1, block.end_line).join('\n'));
      await version.getByText('Open in full file').click();
      const declaration = page.locator('.highlight .declaration:visible');
      assert.equal(await declaration.getAttribute('aria-label'), block.address);
      await declaration.press('Enter');
      await inspector.waitFor();
      assert.equal(await inspector.locator('header code').innerText(), block.node);
      await inspector.getByRole('button', { name: 'Configuration', exact: true }).click();
    }
    await inspector.getByRole('button', { name: 'Security settings', exact: false }).click();
    assert.match(await page.getByRole('textbox', { name: 'Message MAGI' }).inputValue(), /security settings declared/);
    await inspector.getByRole('button', { name: 'Ask MAGI', exact: true }).click();
    const composer = page.getByRole('textbox', { name: 'Message MAGI' });
    assert.ok((await composer.inputValue()).includes(example.expected.selected));
    assert.equal(await page.getByLabel('Attached context').locator('.context-chip').count(), 1);
    await page.screenshot({ path: join(output, file('ask.png')) });

    const submitted = page.waitForRequest((request) => request.method() === 'POST' && new URL(request.url()).pathname === '/api/v1/conversations');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    const body = (await submitted).postDataJSON();
    assert.equal(body.run_id, run.run_id);
    assert.deepEqual(body.context, [{ kind: 'resource', id: example.expected.selected }]);
    await page.locator('.assistant-turn .message-body').filter({ hasText: example.expected.selected }).waitFor();
    await page.screenshot({ path: join(output, file('answer.png')) });

    // Mobile selection switches back to chat and preserves the exact resource context.
    await page.setViewportSize({ width: 390, height: 844 });
    const panels = page.getByRole('navigation', { name: 'Main panels' });
    await panels.getByRole('button', { name: 'Results', exact: true }).click();
    await pick(page.getByLabel('Select resource'), example.expected.selected);
    await inspector.getByRole('button', { name: 'Ask MAGI', exact: true }).click();
    assert.equal(await panels.getByRole('button', { name: 'Conversation', exact: true }).getAttribute('aria-pressed'), 'true');
    assert.ok((await composer.inputValue()).includes(example.expected.selected));
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
    await page.screenshot({ path: join(output, file('mobile.png')) });
    assert.deepEqual(errors, []);
    assert.deepEqual(external, []);
    Object.assign(result, { passed: true, run_id: run.run_id, region: graph.region, nodes: graph.nodes.length,
      xml_sha256: xmlHash, renderer, selected_resource: body.context[0].id,
      screenshots: Object.fromEntries(['workspace', 'diagram', 'ask', 'answer', 'mobile'].map((name) => [name, file(`${name}.png`)])) });
  } catch (error) {
    result.error = error.message;
    await page.screenshot({ path: join(output, file('failure.png')) }).catch(() => {});
    throw error;
  } finally { result.elapsed_ms = Math.round(performance.now() - started); await page.close(); }
});

function escape(value) { return String(value).replace(/[&<>"']/g, (character) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[character])); }

after(async () => {
  try {
    const report = { protocol: 'magi.architecture-ui.v1', provider: 'fixture', evaluated_at: new Date().toISOString(),
      passed: outcomes.filter((item) => item.passed).length, total: outcomes.length,
      aws_resources_created: false, live_llm_calls: false, cases: outcomes };
    await writeFile(join(output, 'report.json'), JSON.stringify(report, null, 2));
    const html = `<!doctype html><html lang="en"><meta charset="utf-8"><title>MAGI · Architecture checks</title>
      <style>body{margin:0;padding:35px;background:#f2f7ff;color:#29486e;font:14px/1.6 system-ui,sans-serif}header{display:flex;align-items:center;justify-content:space-between;margin-bottom:25px}h1{margin:0;font-size:28px;letter-spacing:-1px}header p{margin:5px 0;color:#7089ab}.badge{padding:8px 14px;border:1px solid #d2e4ff;border-radius:20px;background:#e4efff;color:#4d7dba}main{display:grid;grid-template-columns:1fr 1fr;gap:22px}article{padding:20px;border:1px solid #dce7f7;border-radius:16px;background:white}h2{font-size:17px;margin:0 0 5px}article p{color:#7890af;font-size:12px;margin:0 0 10px}img{display:block;width:100%;height:340px;object-fit:contain;border-radius:8px}footer{margin-top:25px;font-size:12px;color:#7f94b2}a{color:#4f80bf}</style>
      <header><div><h1>Four ideas. Real Terraform. Clickable architecture.</h1><p>MAGI · Light blue workspace · Draw.io AWS shapes</p></div><span class="badge">${report.passed} / ${report.total} passed</span></header>
      <main>${outcomes.map((item, index) => `<article><h2>0${index + 1} · ${escape(item.title)}</h2><p>${escape(item.region || '')} · ${item.nodes || 0} resources · ${item.passed ? 'PASS' : 'FAIL'}</p>${item.screenshots ? `<a href="${escape(item.screenshots.workspace)}"><img src="${escape(item.screenshots.diagram)}" alt="${escape(item.title)}"></a><a href="${escape(item.screenshots.ask)}">View resource question →</a>` : `<p>${escape(item.error)}</p>`}</article>`).join('')}</main>
      <footer>Generated and checked with the offline fixture. No AWS resources deployed. Arrows represent Terraform references; they do not prove network reachability. Full evidence: report.json.</footer></html>`;
    await writeFile(join(output, 'index.html'), html);
    if (fixture) {
      const gallery = await fixture.browser.newPage({ viewport: { width: 1280, height: 1100 }, deviceScaleFactor: 1 });
      await gallery.goto(pathToFileURL(join(output, 'index.html')).href);
      await gallery.screenshot({ path: join(output, 'gallery.png'), fullPage: true });
      await gallery.close();
    }
    console.log(JSON.stringify({ passed: report.passed, total: report.total, output }));
  } finally { await fixture?.close(); }
});

async function openWebsite(page) {
  const example = cases.find(item => item.id === 'public-web-container');
  const run = await generate(example);
  await page.addInitScript(({ id, text }) => window === window.top && localStorage.setItem('iac-studio.runs', JSON.stringify({
    active: id, runs: [{ id, prompt: text, status: 'SUCCEEDED' }],
  })), { id: run.run_id, text: example.prompt });
  await page.goto(fixture.baseURL);
  await page.getByRole('button', { name: 'Results', exact: true }).click();
  return run;
}

test('restricting website traffic applies cleanly and undo requires confirmation', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 390, height: 844 } });
  try {
    await openWebsite(page);
    await pick(page.getByLabel('Select resource'), 'aws_security_group.app');
    await page.getByLabel('Allowed source for HTTP 80 (IPv4 CIDR)').fill('203.0.113.0/24');
    await page.locator('.edit-bar .primary').click();
    const dialog = page.locator('.edit-dialog');
    await dialog.locator('pre').waitFor();
    assert.equal(await dialog.locator('input[type=checkbox]').count(), 0);
    await dialog.locator('.primary').click();
    await page.getByRole('button', { name: 'Undo', exact: true }).click();
    await dialog.getByRole('checkbox', { name: /Allow more addresses/ }).waitFor();
    assert.ok(await dialog.locator('.primary').isDisabled());
  } finally { await page.close(); }
});

test('website preview keeps a stale disk draft after a concurrent edit', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 390, height: 844 } });
  try {
    const run = await openWebsite(page);
    await page.frameLocator('.drawio-frame').getByText('EC2', { exact: true }).click();
    const disk = page.getByLabel('System disk (GiB)');
    await disk.fill('40');
    await page.locator('.edit-bar .primary').click();
    const dialog = page.locator('.edit-dialog');
    await dialog.locator('pre').waitFor();
    assert.match(await dialog.innerText(), /volume_size = 40/);
    assert.equal(await dialog.locator('input[type=checkbox]').count(), 0);
    const path = '/api/v1/runs/' + run.run_id + '/edits';
    const body = { scope: 'aws_instance.app', version: run.run_version, language: 'en', changes: { disk_size: 32 } };
    const { token } = await api(path, { ...body, action: 'preview' });
    await api(path, { ...body, token, action: 'apply' });
    await dialog.locator('.primary').click();
    await dialog.getByText(/A newer version exists/).waitFor();
    await dialog.getByRole('button', { name: 'Close' }).click();
    assert.equal(await disk.inputValue(), '40');
  } finally { await page.close(); }
});
