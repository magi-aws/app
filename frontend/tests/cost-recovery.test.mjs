import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { startBrowserFixture } from './support/browser-fixture.mjs';

let fixture, run;
before(async () => {
  fixture = await startBrowserFixture();
  const response = await fetch(fixture.baseURL+'/api/v1/runs', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text: 'Create a private S3 bucket with versioning in Tokyo.' }) });
  run = await response.json();
  for (let i=0;i<100;i++) {
    run = await (await fetch(fixture.baseURL+'/api/v1/runs/'+run.run_id)).json();
    if (run.status === 'SUCCEEDED') return;
    await new Promise(resolve => setTimeout(resolve, 20));
  }
  throw new Error('Fixture run did not complete');
});
after(async () => { await fixture?.close(); });

test('a price timeout preserves the scenario, keeps the app connected and reuses its key on retry', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 390, height: 844 } });
  let release;
  const held = new Promise(resolve => { release = resolve; });
  const keys = [];
  try {
    await page.addInitScript(value => localStorage.setItem('iac-studio.runs', JSON.stringify({ active: value.run_id,
      runs: [{ id: value.run_id, prompt: 'S3 test', status: 'SUCCEEDED' }] })), run);
    await page.route('**/api/v1/runs/*/cost', async route => {
      if (route.request().method() !== 'POST') return route.continue();
      keys.push(route.request().headers()['idempotency-key']);
      if (keys.length === 1) { await held; try { await route.abort(); } catch {} return; }
      const response = await route.fetch();
      const cost = await response.json();
      await route.fulfill({ json: { ...cost, status: 'PARTIAL', monthly_subtotal: '0',
        lines: cost.lines.map(line => ({ ...line, status: 'PRICED', monthly_cost: '0' })) } });
    });
    await page.goto(fixture.baseURL+'/#/assistant/cost');
    await page.getByRole('button', { name: /^Edit usage: aws_s3_bucket/ }).click();
    const input = page.getByLabel('Average S3 Standard storage GiB per bucket', { exact: true });
    await input.fill('432');
    // Shorten only the estimate deadline, retaining real browser abort behavior.
    await page.evaluate(() => {
      const timeout = AbortSignal.timeout.bind(AbortSignal);
      window.restoreCostTimeout = () => { AbortSignal.timeout = timeout; };
      AbortSignal.timeout = milliseconds => timeout(milliseconds === 12000 ? 80 : milliseconds);
    });
    await page.getByRole('button', { name: 'Save and recalculate', exact: true }).click();
    await page.getByText('Price lookup is temporarily unavailable. Your saved infrastructure is still available; try calculating again.', { exact: true }).waitFor();
    assert.equal(await input.inputValue(), '432');
    assert.equal(await page.locator('.layout').getAttribute('data-connection'), 'ready');
    await page.evaluate(() => window.restoreCostTimeout());
    await page.getByRole('button', { name: 'Save and recalculate', exact: true }).click();
    await page.getByText('$0.00 / month', { exact: true }).waitFor();
    assert.equal(keys.length, 2);
    assert.equal(keys[0], keys[1]);
    assert.equal(await input.count(), 0, 'A saved edit closes');
    await page.getByText('$0.00 for 12 months', { exact: true }).waitFor();
    await page.getByRole('button', { name: /^Edit usage: aws_s3_bucket/ }).click();
    assert.equal(await input.inputValue(), '432');
    await page.getByText('Partial estimate for priced resources. Review excluded charges below.', { exact: true }).waitFor();
  } finally { release(); await page.close(); }
});

test('website choices explain region and instance resources and keep the selected option value', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 320, height: 700 } });
  try {
    await page.goto(fixture.baseURL);
    await page.locator('.survey .delegate').click();
    await page.getByRole('textbox', { name: 'Message MAGI' }).fill('Create a server for my website.');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await page.getByRole('textbox', { name: 'Your answer', exact: true }).fill('Next.js');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    const options = page.getByLabel('Suggested answers', { exact: true });
    await options.getByText('Starting point near Southeast Asian visitors.', { exact: true }).waitFor();
    await options.getByRole('radio', { name: /Singapore/ }).click();
    await options.getByText('2 vCPU · 2 GiB RAM', { exact: true }).waitFor();
    assert.equal(await page.getByText('2,000 daily users', { exact: false }).count(), 0);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 320);
    await options.getByRole('radio', { name: /Large, demanding apps/ }).click();
    await page.getByText('Prepare the server first, or run your public Docker image?', { exact: false }).waitFor();
    await options.getByRole('radio', { name: /^Prepare the server first/ }).click();
    const sent = page.waitForResponse(response => response.url().includes('/messages') && response.request().method() === 'POST');
    await options.getByRole('button', { name: 'Submit answers' }).click();
    const state = await (await sent).json();
    assert.equal(state.messages.filter(message => message.role === 'user').at(-1).text.split(' · ')[1], 'Large, demanding apps (t3.medium)');
    assert.equal(state.card.settings[0], 't3.medium');
  } finally { await page.close(); }
});
