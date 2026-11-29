import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { access, mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { after, before, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const backend = fileURLToPath(new URL('../../backend/', import.meta.url));
const python = process.env.IAC_TEST_PYTHON || join(backend, '.venv', 'bin', 'python');
let directory;
let server;
let browser;
let baseURL;

before(async () => {
  await access(python);
  directory = await mkdtemp(join(tmpdir(), 'magi-aws-e2e-'));
  server = spawn(python, ['-B', '-m', 'iac_studio', '--port', '0', '--db', join(directory, 'runs.sqlite')], {
    cwd: backend,
    env: { ...process.env, IAC_LLM_PROVIDER: 'fixture', IAC_VALIDATION: 'catalog', IAC_WORKFLOW: 'python', IAC_API_TOKEN: '' },
  });
  baseURL = await new Promise((resolve, reject) => {
    let output = '';
    const timeout = setTimeout(() => reject(new Error(`Backend did not start:\n${output}`)), 10_000);
    const listen = (chunk) => {
      output += chunk;
      const match = output.match(/Uvicorn running on (http:\/\/127\.0\.0\.1:\d+)/);
      if (match) {
        clearTimeout(timeout);
        resolve(match[1]);
      }
    };
    server.stdout.on('data', listen);
    server.stderr.on('data', listen);
    server.once('error', (error) => { clearTimeout(timeout); reject(error); });
    server.once('exit', () => { clearTimeout(timeout); reject(new Error(`Backend stopped:\n${output}`)); });
  });
  browser = await chromium.launch();
});

after(async () => {
  await browser?.close();
  if (server && server.exitCode === null && server.signalCode === null) {
    const ended = new Promise((resolve) => server.once('exit', resolve));
    server.kill();
    const force = setTimeout(() => server.kill('SIGKILL'), 5000);
    await ended;
    clearTimeout(force);
  }
  if (directory) await rm(directory, { force: true, recursive: true });
});

test('complete a run, inspect its artifacts, and ask about the selected context', async () => {
  const page = await browser.newPage({ acceptDownloads: true, viewport: { width: 1440, height: 900 } });
  try {
    const externalRequests = [];
    const browserErrors = [];
    page.on('pageerror', (error) => browserErrors.push(error.message));
    await page.route('**/*', async (route) => {
      const url = new URL(route.request().url());
      if (url.protocol.startsWith('http') && url.origin !== baseURL) {
        externalRequests.push(url.href);
        await route.abort();
      } else {
        await route.continue();
      }
    });
    await page.goto(baseURL);
    assert.equal(await page.title(), 'MAGI-AWS');
    assert.equal(await page.locator('html').getAttribute('lang'), 'en');
    await page.getByRole('heading', { name: 'What would you like to build?' }).waitFor();

    // Hold the first request long enough to verify the in-chat activity indicator.
    let resume;
    const held = new Promise((resolve) => { resume = resolve; });
    await page.route('**/api/v1/runs', async (route) => { await held; await route.continue(); }, { times: 1 });
    await page.getByRole('textbox', { name: 'Message MAGI-AWS' }).fill(
      'Tạo VPC 10.42.0.0/16, subnet private 10.42.1.0/24 và EC2 t3.micro không public IP, không inbound hoặc NAT. Thêm S3 private, bật versioning.',
    );
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    try { await page.locator('.thinking-dots').waitFor(); } finally { resume(); }
    await page.getByText('Which AWS region should I use?', { exact: false }).waitFor();
    await page.reload();
    await page.getByText('Which AWS region should I use?', { exact: false }).waitFor();
    await page.getByRole('textbox', { name: 'Your answer' }).fill('Singapore');
    await page.getByRole('button', { name: 'Send', exact: true }).click();

    const canvas = page.frameLocator('iframe[title="AWS architecture canvas"]');
    await canvas.getByText('AWS Cloud · ap-southeast-1', { exact: true }).waitFor();
    await canvas.getByText('Route table', { exact: true }).waitFor();
    await page.getByRole('button', { name: 'Zoom in' }).click();
    await page.getByRole('button', { name: 'Fit', exact: true }).click();
    await canvas.getByText('EC2', { exact: true }).waitFor();
    assert.equal(await canvas.getByText(/10\.42\.1\.0\/24|t3\.micro/).count(), 0);

    const inspector = page.getByRole('complementary', { name: 'Resource details' });
    await canvas.getByText('Security group', { exact: true }).click();
    await inspector.getByRole('heading', { name: 'Security group', exact: true }).waitFor();
    await inspector.getByText('No inbound rules configured.', { exact: true }).waitFor();
    await inspector.getByText('No outbound rules configured.', { exact: true }).waitFor();
    await inspector.getByText('Terraform attributes', { exact: true }).click();
    assert.match(await inspector.getByText(/"ingress": \[\]/).innerText(), /"egress": \[\]/);
    await inspector.getByRole('button', { name: 'aws_instance.app', exact: true }).click();
    await inspector.getByText('t3.micro', { exact: true }).waitFor();
    assert.equal(await inspector.getByText('Public IPv4', { exact: true }).locator('..').locator('dd').innerText(), 'Disabled');
    await inspector.getByRole('button', { name: 'Close resource details' }).click();
    assert.equal(await inspector.count(), 0);

    await canvas.getByText('VPC', { exact: true }).click();
    await inspector.getByText('10.42.0.0/16', { exact: true }).waitFor();
    await canvas.getByText('Isolated subnet', { exact: true }).click();
    await inspector.getByText('10.42.1.0/24', { exact: true }).waitFor();
    await canvas.getByText('Private S3', { exact: true }).click();
    await inspector.getByText('AES256', { exact: true }).waitFor();
    await inspector.getByRole('button', { name: 'Add to chat', exact: true }).click();
    await page.getByText('Draw.io XML', { exact: true }).click();
    assert.match(await page.locator('.xml-source pre').innerText(), /<mxfile/);
    assert.match(await page.locator('.xml-source pre').innerText(), /magi-aws\.drawio\.v1/);

    await page.getByRole('button', { name: 'Terraform', exact: true }).click();
    await page.getByRole('button', { name: 'Add to chat', exact: true }).click();
    assert.match(await page.locator('.code').innerText(), /aws_s3_bucket_versioning/);
    await page.getByRole('button', { name: 'Checklist', exact: true }).click();
    await page.getByRole('button', { name: 'Add Requested bucket versioning to chat' }).click();
    assert.equal(await page.getByLabel('Attached context').locator('.context-chip').count(), 3);
    await page.getByRole('textbox', { name: 'Message MAGI-AWS' }).fill('What does this configuration verify?');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await page.getByText('aws_s3_bucket.app is a S3 resource', { exact: false }).waitFor();
    await page.reload();
    await page.getByText('aws_s3_bucket.app is a S3 resource', { exact: false }).waitFor();

    const downloaded = page.waitForEvent('download');
    await page.getByRole('link', { name: 'Download Terraform ZIP' }).click();
    assert.equal((await downloaded).suggestedFilename(), 'terraform.zip');
    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByRole('button', { name: 'Architecture', exact: true }).click();
    await canvas.getByText('Security group', { exact: true }).click();
    await inspector.getByText('No inbound rules configured.', { exact: true }).waitFor();
    assert.ok(await inspector.evaluate((panel) => panel.scrollWidth <= panel.clientWidth));
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth === innerWidth));
    assert.deepEqual(externalRequests, []);
    assert.deepEqual(browserErrors, []);
  } finally {
    await page.close();
  }
});

test('report an unsupported request in chat without publishing artifacts', async () => {
  const page = await browser.newPage();
  try {
    await page.goto(baseURL);
    await page.getByRole('textbox', { name: 'Message MAGI-AWS' }).fill('Create S3 and DynamoDB for Terraform state.');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await page.getByText('UNSUPPORTED_REQUIREMENT', { exact: true }).waitFor();
    assert.equal(await page.getByRole('link', { name: 'Download Terraform ZIP' }).count(), 0);
  } finally {
    await page.close();
  }
});
