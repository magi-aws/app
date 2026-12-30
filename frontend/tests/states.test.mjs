import { openSettings } from './support/browser-fixture.mjs';
import { readdir, readFile } from 'node:fs/promises';
import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { pick, pickPreference, startBrowserFixture } from './support/browser-fixture.mjs';
let fixture;
before(async () => { fixture = await startBrowserFixture(); });
after(async () => { await fixture?.close(); });

for (const [status, code, heading] of [
  [503, 'BACKEND_NOT_READY', 'Getting ready'],
  [503, 'MAINTENANCE_MODE', 'Under maintenance'],
  [502, 'BAD_GATEWAY', 'Temporarily unavailable'],
  [504, 'GATEWAY_TIMEOUT', 'The request took too long'],
  [401, 'UNAUTHORIZED', 'Access could not be verified'],
  [403, 'FORBIDDEN', 'Access is restricted'],
  [429, 'RATE_LIMITED', 'Too many requests'],
  [500, 'INTERNAL_ERROR', 'We could not complete this request'],
]) test(`readiness ${status}/${code} has a clear state and safe retry`, async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 390, height: 844 } });
  try {
    await page.clock.install();
    let failed = true, writes = 0;
    page.on('request', (request) => { if (request.url().includes('/api/') && request.method() === 'POST') writes++; });
    await page.route('**/api/v1/ready', (route) => failed ? route.fulfill({ status, headers: { 'Retry-After': '1', 'X-Request-ID': 'safe-reference' }, json: { error: { code, message: 'private-upstream-body' } } }) : route.continue());
    await page.goto(fixture.baseURL);
    await page.getByRole('heading', { name: heading, exact: true }).waitFor();
    assert.equal(await page.getByText('private-upstream-body').count(), 0);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
    failed = false;
    if (status === 429) {
      assert.equal(await page.locator('.service-state-actions button').first().isDisabled(), true);
      await page.clock.runFor(5000);
    } else await page.locator('.service-state-actions button').first().click();
    await page.locator('.survey .delegate').click();
    await page.getByRole('textbox', { name: 'Write a message' }).waitFor();
    assert.equal(writes, 0);
  } finally { await page.close(); }
});

test('outage keeps an editable draft, recovers read-only and never resends a mutation', async () => {
  const page = await fixture.browser.newPage();
  try {
    await page.clock.install();
    await page.goto(fixture.baseURL);
    await page.locator('.survey .delegate').click();
    const input = page.getByRole('textbox', { name: 'Write a message' });
    await input.fill('Keep my draft');
    await page.clock.install();
    let failed = true, writes = 0;
    page.on('request', (request) => { if (request.url().includes('/conversations') && request.method() === 'POST') writes++; });
    await page.route('**/api/v1/ready', (route) => failed ? route.fulfill({ status: 503, json: { error: { code: 'MAINTENANCE_MODE' } } }) : route.continue());
    await page.clock.runFor(30_000);
    await page.getByRole('heading', { name: 'Under maintenance', exact: true }).waitFor();
    await input.fill('Keep my draft, still editable');
    assert.equal(await page.getByRole('button', { name: 'Send', exact: true }).isDisabled(), true);
    failed = false;
    await page.getByRole('button', { name: 'Try again', exact: true }).click();
    await page.locator('.layout[data-connection="ready"]').waitFor();
    assert.equal(await input.inputValue(), 'Keep my draft, still editable');
    assert.equal(writes, 0);
  } finally { await page.close(); }
});

test('Vietnamese copy persists, preserves drafts and fits a narrow screen', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 320, height: 700 } });
  try {
    await page.goto(fixture.baseURL);
    await pickPreference(page.getByRole('group', { name: 'Interface language' }), 'vi');
    await page.getByRole('heading', { name: 'Bạn muốn làm gì trên AWS?' }).waitFor();
    await page.locator('.survey .delegate').click();
    const input = page.getByRole('textbox', { name: 'Nhập tin nhắn' });
    await input.fill('My exact draft');
    await pickPreference(page.getByRole('group', { name: 'Ngôn ngữ giao diện' }), 'en');
    assert.equal(await page.getByRole('textbox', { name: 'Write a message' }).inputValue(), 'My exact draft');
    await pickPreference(page.getByRole('group', { name: 'Interface language' }), 'vi');
    assert.equal(await page.locator('.result, .mobile-panels').count(), 0);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 320);
    await page.reload();
    await openSettings(page);
    await page.getByRole('group', { name: 'Ngôn ngữ giao diện' }).waitFor();
    assert.equal(await page.locator('html').getAttribute('lang'), 'vi');
  } finally { await page.close(); }
});

test('the workspace has no admin screens, links or API, whatever the role', async () => {
  const page = await fixture.browser.newPage();
  try {
    await page.goto(fixture.baseURL + '/#/observability/logs');
    await page.getByRole('heading', { name: 'What do you want to build on AWS?', exact: true }).waitFor();
    assert.equal(await page.getByRole('button', { name: 'Observability', exact: true }).count(), 0);
    await page.keyboard.press('Control+k');
    await page.getByRole('combobox', { name: 'Search pages and conversations' }).fill('logs');
    await page.getByText('No matching pages or conversations.').waitFor();
    for (const path of ['operations', 'status', 'integrations/mcp']) {
      assert.equal((await fetch(`${fixture.baseURL}/api/v1/${path}`)).status, 404, path);
    }
    assert.equal((await fetch(`${fixture.adminURL}/api/v1/conversations`)).status, 404, 'The admin app cannot read conversations');
  } finally { await page.close(); }
});

test('the admin app turns a signed-in member away without asking for admin data', async () => {
  const page = await fixture.browser.newPage();
  try {
    await page.route('**/api/v1/ready', (route) => route.fulfill({ json: { status: 'ready', engine_mode: 'embedded', role: 'user' } }));
    let adminRequests = 0;
    page.on('request', (request) => { if (/\/api\/v1\/(operations|status)$/.test(request.url())) adminRequests++; });
    await page.goto(fixture.adminURL + '/#/logs');
    await page.getByRole('heading', { name: 'Access is restricted', exact: true }).waitFor();
    assert.equal(adminRequests, 0);
  } finally { await page.close(); }
});

test('standalone hosting fallback works without application scripts', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 320, height: 700 } });
  try {
    await page.goto(fixture.baseURL + '/unavailable.html');
    assert.equal(await page.locator('script[src]').count(), 0);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 320);
    await page.getByRole('heading').waitFor();
  } finally { await page.close(); }
});

test('a previous access failure recovers on return to the tab after backend restart without replaying work', async () => {
  const page = await fixture.browser.newPage();
  try {
    let unavailable = true, writes = 0;
    page.on('request', (request) => { if (request.url().includes('/api/') && request.method() === 'POST') writes++; });
    await page.route('**/api/v1/ready', (route) => unavailable
      ? route.fulfill({ status: 401, json: { error: { code: 'UNAUTHORIZED' } } }) : route.continue());
    await page.goto(fixture.baseURL);
    await page.getByRole('heading', { name: 'Access could not be verified', exact: true }).waitFor();
    unavailable = false;
    await page.evaluate(() => window.dispatchEvent(new Event('focus')));
    await page.locator('.survey .delegate').click();
    await page.getByRole('textbox', { name: 'Write a message' }).waitFor();
    assert.equal(writes, 0);
  } finally { await page.close(); }
});

for (const automatic of [false, true]) test(`${automatic ? 'automatic' : 'manual'} engine reconnection retries only failed artifacts`, async () => {
  const page = await fixture.browser.newPage();
  try {
    await page.goto(fixture.baseURL);
    await page.locator('.survey .delegate').click();
    await page.getByRole('textbox', { name: 'Write a message' }).fill('Create a private S3 bucket with versioning in Tokyo.');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await page.getByRole('button', { name: /^(Create the code|Tạo code)$/ }).click();
    const resource = page.getByLabel('Select resource', { exact: true });
    await resource.waitFor();
    let offline = true, writes = 0;
    const requests = { 'graph.json': 0, 'architecture.drawio': 0, 'main.tf': 0 };
    const error = { code: 'ENGINE_UNAVAILABLE' };
    page.on('request', request => { if (request.method() === 'POST') writes++; });
    await page.route('**/api/v1/conversations/*', async route => {
      if (!offline) return route.continue();
      const response = await route.fetch();
      await route.fulfill({ json: { ...await response.json(), engine_error: error } });
    });
    await page.route('**/api/v1/runs/*/artifacts/*', route => {
      const file = route.request().url().split('/').at(-1);
      requests[file]++;
      if (offline && (!automatic || file === 'main.tf')) return route.fulfill({ status: 503, json: { error } });
      return route.continue();
    });
    await page.reload();
    const retry = page.getByRole('button', { name: 'Retry engine connection' });
    await retry.waitFor();
    if (automatic) {
      await pick(resource, 'aws_s3_bucket.app');
      await page.getByRole('button', { name: 'Source code', exact: true }).click();
    }
    await page.locator('.result .service-state-unavailable:visible').waitFor();
    offline = false;
    if (!automatic) await retry.click();
    await retry.waitFor({ state: 'hidden' });
    await page.locator('.result .service-state-unavailable').first().waitFor({ state: 'detached', timeout: 5000 });
    if (!automatic) await page.getByRole('button', { name: 'Source code', exact: true }).click();
    await page.locator('.code:visible').filter({ hasText: 'aws_s3_bucket_versioning' }).waitFor();
    await page.getByRole('button', { name: 'Architecture', exact: true }).click();
    await resource.waitFor();
    if (automatic) assert.equal(await resource.evaluate(element => element.value), 'aws_s3_bucket.app');
    assert.deepEqual(requests, { 'graph.json': automatic ? 1 : 2, 'architecture.drawio': automatic ? 1 : 2, 'main.tf': 2 });
    assert.equal(writes, 0);
  } finally { await page.close(); }
});

test('production workspace chunks exclude admin requests, screens, translations and styles', async () => {
  const assets = new URL('../dist/assets/', import.meta.url);
  const chunks = (await readdir(assets)).filter(name => /\.(js|css)$/.test(name));
  assert.ok(chunks.some(name => name.endsWith('.js')));
  for (const name of chunks) {
    const code = await readFile(new URL(name, assets), 'utf8');
    assert.doesNotMatch(code, /\/api\/v1\/(operations|status|integrations\/mcp)|admin-sidebar|admin-brand|operations-page|Langfuse|Admin sections|Trace explorer|Your observability stack/, name);
  }
});
