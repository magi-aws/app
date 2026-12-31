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
    for (const node of graph.nodes.filter(n => !['internet', 'visitor'].includes(n.type))) {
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
    await frame.getByText(`AWS Cloud`, { exact: true }).waitFor();
    const renderer = await frame.locator('body').evaluate(() => ({
      drawio: typeof GraphViewer === 'function',
      awsShapes: Boolean(mxStencilRegistry.getStencil('mxgraph.aws4.s3')),
    }));
    assert.ok(renderer.drawio && renderer.awsShapes, 'The real Draw.io viewer and AWS shapes must be loaded');
    await page.getByRole('button', { name: 'Fit', exact: true }).click();
    if (example.id === 'public-web-container') {
      await frame.getByText('Internet', { exact: true }).waitFor();
      await frame.getByText('HTTP', { exact: true }).waitFor();
      await frame.getByText('Internet gateway', { exact: true }).waitFor();
      assert.equal(await frame.getByText(/^Security group/).count(), 0);
      assert.equal(graph.edges.filter((edge) => edge.kind === 'traffic').length, 2);
      // Both the default preview and the image export must retain traffic paths.
      await page.locator('[popovertarget=downloads]').click();
      const downloaded = page.waitForEvent('download');
      await page.getByRole('button', { name: 'Download image SVG', exact: true }).click();
      const source = await readFile(await (await downloaded).path(), 'utf8');
      assert.match(source, /Internet/);
      assert.match(source, /HTTP/);
      assert.doesNotMatch(source, /Security group/);
      await frame.locator('svg').getByText('Internet', { exact: true }).click();
      assert.equal(await page.getByRole('complementary', { name: 'Resource details' }).count(), 0);
    } else {
      assert.equal(graph.edges.filter((edge) => edge.kind === 'traffic').length, example.expected.traffic ?? 0);
    }
    await page.screenshot({ path: join(output, file('workspace.png')) });
    await page.locator('.drawio-frame').screenshot({ path: join(output, file('diagram.png')) });

    // Mouse selection must point to the exact Terraform address, not a label guess.
    if (example.expected.selected.startsWith('aws_security_group.')) {
      await page.getByRole('button', { name: 'Details', exact: true }).click();
    }
    await frame.getByText(new RegExp('^' + example.expected.click_label + '(: .*)?$')).nth(example.expected.click_index || 0).click();
    const inspector = page.getByRole('complementary', { name: 'Resource details' });
    await inspector.locator(`.resource-card[aria-current=true] h3[title="${example.expected.selected}"]`).waitFor();
    await inspector.getByText('Loading resource details…', { exact: true }).first().waitFor({ state: 'hidden' });
    const cards = inspector.locator('.resource-card');
    assert.equal(await cards.count(), 1 + graph.nodes.filter(n => !['internet', 'visitor'].includes(n.type)).length);
    for (const card of await cards.all()) {
      const rows = await card.locator('dt').count();
      assert.ok(rows > 0 && rows <= 3, await card.innerText());
    }
    assert.equal(await page.getByLabel('Select resource').evaluate(element => element.value), example.expected.selected);
    assert.ok(await frame.locator('[stroke="#4d8ee8"]').count(), 'The selected Draw.io node must be highlighted');
    if (example.id === 'private-ec2-s3') {
      await page.getByRole('button', { name: 'Source code', exact: true }).click();
      await page.locator('.declaration[aria-label="aws_security_group.app"]').click();
      await inspector.locator('.resource-card[aria-current=true] h3[title="aws_security_group.app"]').waitFor();
      await frame.getByText(/^Security group/).waitFor();
      await page.locator('.resource-card[aria-current=true] .configure').click();
      await inspector.getByRole('button', { name: 'Amazon EC2', exact: true }).click();
    }
    if (example.id === 'isolated-two-subnets') {
      await inspector.getByRole('button', { name: 'Close resource details' }).click();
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
        await page.locator('.resource-card[aria-current=true] .configure').click();
        await inspector.locator('input[aria-label="Address range (IPv4 CIDR)"][value="10.20.2.0/24"]').waitFor();
      } finally { release(); }
      await inspector.getByRole('button', { name: 'Code', exact: true }).click();
      const subnet = await inspector.locator('.source').innerText();
      assert.ok(subnet.includes('10.20.2.0/24') && !subnet.includes('10.20.1.0/24'));
      await inspector.getByRole('button', { name: 'Configuration', exact: true }).click();
    }
    if (example.id === 'private-s3-tokyo') {
      await page.locator('.resource-card[aria-current=true] .configure').click();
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
      assert.equal(await inspector.locator('header h3').getAttribute('title'), block.node);
      await inspector.getByRole('button', { name: 'Configuration', exact: true }).click();
    }
    assert.equal(await inspector.getByRole('button', { name: 'Security settings' }).count(), 0);
    assert.equal(await page.getByRole('textbox', { name: 'Write a message' }).inputValue(), '');
    await page.locator('.resource-card[aria-current=true] .resource-actions > button, .resource-inspector-head .resource-actions > button').click();
    await inspector.getByRole('button', { name: 'Ask about this', exact: true }).click();
    const composer = page.getByRole('textbox', { name: 'Write a message' });
    await composer.fill('What is this for?');
    assert.equal(await page.getByLabel('Attached context').locator('.context-chip').count(), 1);
    await page.screenshot({ path: join(output, file('ask.png')) });

    const submitted = page.waitForRequest((request) => request.method() === 'POST' && new URL(request.url()).pathname === '/api/v1/conversations');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    const body = (await submitted).postDataJSON();
    assert.equal(body.run_id, run.run_id);
    await page.locator('.user-turn[data-pending]').waitFor({ state: 'hidden' });
    assert.deepEqual(body.context, [{ kind: 'resource', id: example.expected.selected }]);
    await page.locator('.assistant-turn .message-body').last().filter({ hasText: /Amazon|Security group|Subnet/ }).waitFor();
    await page.screenshot({ path: join(output, file('answer.png')) });

    // Mobile selection switches back to chat and preserves the exact resource context.
    await page.setViewportSize({ width: 390, height: 844 });
    const panels = page.getByRole('navigation', { name: 'Main panels' });
    await panels.getByRole('button', { name: 'Results', exact: true }).click();
    await pick(page.getByLabel('Select resource'), example.expected.selected);
    await page.locator('.resource-card[aria-current=true] .resource-actions > button, .resource-inspector-head .resource-actions > button').click();
    await inspector.getByRole('button', { name: 'Ask about this', exact: true }).click();
    assert.equal(await panels.getByRole('button', { name: 'Conversation', exact: true }).getAttribute('aria-pressed'), 'true');
    assert.equal(await page.getByLabel('Ngữ cảnh đính kèm').locator('.context-chip').count(), 1);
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
    await page.locator('.resource-card[aria-current=true] .configure').click();
    await page.getByLabel('Allowed source for HTTP 80 (IPv4 CIDR)').fill('203.0.113.0/24');
    await page.locator('.review-code > summary').click();
    const dialog = page.locator('.edit-bar');
    await dialog.locator('pre').waitFor();
    assert.equal(await dialog.locator('input[type=checkbox]').count(), 0);
    await dialog.locator('.primary').click();
    if (await page.locator('.resource-card[aria-current=true]').count()) {
      await page.locator('.resource-card[aria-current=true] .resource-actions > button, .resource-inspector-head .resource-actions > button').click();
    }
    await page.getByRole('button', { name: 'Undo', exact: true }).click();
    await dialog.getByRole('checkbox', { name: /Allow more addresses/ }).waitFor();
    assert.ok(await dialog.locator('.primary').isDisabled());
    await dialog.getByRole('checkbox', { name: /Allow more addresses/ }).check();
    await dialog.locator('.primary').click();
    await dialog.waitFor({ state: 'hidden' });
    await pick(page.getByLabel('Select resource'), 'aws_security_group.app');
    await page.locator('[data-setting=http_source]').getByText('Everyone').waitFor();
  } finally { await page.close(); }
});

test('website preview keeps a stale disk draft after a concurrent edit', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 390, height: 844 } });
  try {
    const run = await openWebsite(page);
    await page.frameLocator('.drawio-frame').getByText('Amazon EC2', { exact: true }).click();
    await page.locator('.resource-card[aria-current=true] .configure').click();
    const disk = page.getByLabel('System disk (GiB)');
    await disk.fill('40');
    await page.locator('.review-code > summary').click();
    const dialog = page.locator('.edit-bar');
    await dialog.locator('pre').waitFor();
    assert.match(await dialog.innerText(), /volume_size = 40/);
    assert.equal(await dialog.locator('input[type=checkbox]').count(), 0);
    const path = '/api/v1/runs/' + run.run_id + '/edits';
    const body = { scope: 'aws_instance.app', version: run.run_version, language: 'en', changes: { disk_size: 32 } };
    const { token } = await api(path, { ...body, action: 'preview' });
    await api(path, { ...body, token, action: 'apply' });
    await dialog.locator('.primary').click();
    await dialog.getByText(/A newer version exists/).waitFor();
    await page.locator('.resource-back').click();
    await page.locator('.resource-card[aria-current=true] .configure').click();
    assert.equal(await disk.inputValue(), '40');
  } finally { await page.close(); }
});

test('diagram, cards, links, keyboard and the docked review share one selection and draft', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 1280, height: 800 }, colorScheme: 'dark' });
  await page.addInitScript(() => window === window.top && localStorage.setItem('magi.theme', 'dark'));
  page.setDefaultTimeout(12000);
  try {
    const example = cases.find(item => item.id === 'public-web-container');
    const run = await generate(example);
    await page.addInitScript(id => window === window.top && localStorage.setItem('iac-studio.runs', JSON.stringify({
      active: id, runs: [{ id, prompt: 'Website', status: 'SUCCEEDED' }],
    })), run.run_id);
    await page.goto(fixture.baseURL);
    const frame = page.frameLocator('.drawio-frame');
    const gateway = frame.locator('[aria-label="Internet gateway"]');
    const badge = frame.locator('path[pointer-events="none"] + path[fill="#232f3e" i]');
    await badge.waitFor();
    assert.deepEqual(await badge.evaluate(el => {
      const style = getComputedStyle(el);
      return [style.fill, style.outlineColor, style.outlineWidth, getComputedStyle(el.previousElementSibling).stroke];
    }), ['rgb(35, 47, 62)', 'rgb(107, 107, 120)', '1px', 'rgb(107, 107, 120)']);
    const filters = await frame.locator('path[pointer-events="none"] + path').evaluateAll(paths => paths.map(p => getComputedStyle(p).filter));
    assert.ok(filters.length >= 4 && filters.every(filter => filter.includes('#badge')));
    await gateway.click({ force: true });
    await page.locator('.resource-card[aria-current=true][data-resource="aws_internet_gateway.app"]').waitFor();
    await page.keyboard.press('Escape');
    const server = frame.getByText('Amazon EC2', { exact: true });
    await server.dblclick();
    const panel = page.locator('.resource-inspector');
    const back = panel.locator('.resource-back');
    await back.waitFor();
    await panel.locator('[data-setting=volume_size] input').waitFor();
    for (const key of ['instance_type', 'ami', 'user_data', 'user_data_replace_on_change', 'depends_on',
      'subnet_id', 'vpc_security_group_ids', 'associate_public_ip_address', 'iam_instance_profile',
      'http_tokens', 'http_put_response_hop_limit', 'encrypted', 'volume_type', 'role', 'policy_arn']) {
      assert.equal(await panel.locator('[data-setting=' + key + ']').count(), 1, key);
    }
    assert.equal(await panel.locator('.setting-help').count(), 0);
    await panel.locator('[data-setting=ami] .setting-icon').click();
    await panel.getByText(/An AMI supplies/).waitFor();
    await page.getByLabel('System disk (GiB)').fill('36');
    await pick(page.getByLabel('Server size (instance type)'), 't3.medium');
    await panel.locator('.dirty-dot').waitFor();
    await back.press('Enter');
    const active = panel.locator('.resource-card[aria-current=true]');
    await active.locator('.dirty-dot').waitFor();
    assert.match(await active.innerText(), /36 GiB/);
    const review = page.locator('.edit-bar');
    await review.getByText('2 changes').waitFor();
    assert.match(await review.innerText(), /20 → 36/);
    assert.match(await review.innerText(), /t3.small → t3.medium/);
    assert.ok(await review.locator('.primary').isDisabled());
    await review.getByRole('checkbox', { name: /Override my original request/ }).check();
    assert.ok(await review.locator('.primary').isEnabled());
    await review.locator('.review-code summary').click();
    assert.match(await review.innerText(), /volume_size = 36/);
    const box = await review.boundingBox();
    const dock = await panel.boundingBox();
    assert.ok(box.x >= dock.x && box.y + box.height <= dock.y + dock.height);
    await review.getByRole('button', { name: 'Cancel' }).click();
    assert.match(await active.innerText(), /20 GiB/);
    assert.equal(await panel.locator('.dirty-dot').count(), 0);
    assert.equal(await active.locator('[data-setting=subnet_id]').count(), 0);
    await active.locator('.configure').click();
    await panel.locator('[data-setting=subnet_id] button.resource-link').click();
    assert.equal(await active.getAttribute('data-resource'), 'aws_subnet.public');
    await frame.locator('.dimmed').first().waitFor();
    const route = panel.locator('[data-resource="aws_route_table.public"]');
    await route.press('Enter');
    assert.equal(await page.getByLabel('Select resource').evaluate(el => el.value), 'aws_route_table.public');
    assert.match(await active.textContent(), /Routes \(1\)/);
    assert.match(await active.textContent(), /0.0.0.0\/0 → Internet gateway/);
    await active.getByRole('button', { name: 'Internet gateway' }).click();
    assert.equal(await active.getAttribute('data-resource'), 'aws_internet_gateway.app');
    await page.keyboard.press('Escape');
    await frame.locator('.dimmed').first().waitFor({ state: 'detached' });
    assert.equal(await panel.count(), 0);
    await page.getByRole('button', { name: 'Source code', exact: true }).click();
    await page.getByRole('combobox', { name: 'Format', exact: true }).selectOption('CloudFormation');
    await page.locator('.source:visible').filter({ hasText: 'AWS::EC2::RouteTable' }).waitFor();
    await page.getByRole('button', { name: 'Architecture', exact: true }).click();
    await pick(page.getByLabel('Select resource'), 'aws_route_table.public');
    await route.getByText('Routes (1)').waitFor();
    assert.match(await route.textContent(), /0.0.0.0\/0 → Internet gateway/);
    await route.locator('.configure').click();
    await panel.getByRole('button', { name: 'Code', exact: true }).click();
    await panel.locator('.resource-block').filter({ hasText: 'GatewayId' }).waitFor();
    assert.match(await panel.innerText(), /AWS::EC2::Route\b/);
  } finally { await page.close(); }
});

test('configuration controls produce real changes in generated files, including a new port rule', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 900 } });
  page.setDefaultTimeout(12000);
  try {
    const panel = page.locator('.resource-inspector');
    const input = key => panel.locator('[data-setting=' + key + '] input');
    const choose = (key, option) => pick(panel.locator('[data-setting=' + key + '] .picker'), option);
    async function open(id) {
      await pick(page.getByLabel('Select resource'), id);
      await panel.locator('.resource-card[aria-current=true] .configure').click();
    }
    async function check(...patterns) {
      await panel.locator('.review-code summary').click();
      const diff = await panel.locator('.edit-diff .added').allTextContents();
      for (const pattern of patterns) assert.match(diff.join(''), pattern);
      await panel.locator('.edit-bar .secondary').click();
    }
    for (const example of cases.filter(c => ['public-web-container', 'private-ec2-s3'].includes(c.id))) {
      const run = await generate(example);
      // Seed before the app starts, otherwise it can overwrite the entry before a reload.
      await page.addInitScript(id => window === window.top && localStorage.setItem('iac-studio.runs', JSON.stringify({
        active: id, runs: [{ id, prompt: 'Settings', status: 'SUCCEEDED' }],
      })), run.run_id);
      await page.goto(fixture.baseURL);
      await open('aws_instance.app');
      if (example.id === 'public-web-container') {
        await input('image').fill('nginx:alpine');
        await input('port').fill('8080');
        assert.equal(await input('application').count(), 0);
        await check(/nginx:alpine/, /80:8080/);
        await choose('delivery', 'prepare');
        await check(/install -y nginx/);
        await open('aws_security_group.app');
        await input('http_source').fill('203.0.113.0/24');
        await check(/203.0.113.0\/24/);
      } else {
        await choose('instance_type', 't3.small');
        await input('tags').fill('demo');
        await check(/t3.small/, /demo/);
        await open('aws_vpc.app');
        await input('cidr_block').fill('10.42.0.0/20');
        await check(/10.42.0.0\/20/);
        await open('aws_subnet.isolated_1');
        await input('cidr_block').fill('10.42.2.0/24');
        await check(/10.42.2.0\/24/);
        await open('aws_security_group.app');
        await panel.locator('.remove-component').click();
        await input('tcp_port').fill('8443');
        await input('tcp_source').fill('10.42.0.0/24');
        await check(/8443/, /10.42.0.0\/24/);
        await open('region');
        await choose('region', 'ap-northeast-1');
        await check(/ap-northeast-1/);
        await open('aws_s3_bucket.app');
        await input('bucket').fill('magi-' + 'a'.repeat(58));
        await panel.locator('.resource-back').click();
        await panel.locator('[data-setting=versioning] .setting-icon').click();
        await panel.getByRole('switch').click();
        await panel.locator('.review-code').waitFor();
        for (const element of await panel.locator('.resource-scroll, .review-body, .resource-card').all()) {
          assert.ok(await element.evaluate(e => e.scrollWidth <= e.clientWidth));
        }
        await check(/magi-aaaa/);
      }
    }
  } finally { await page.close(); }
});
