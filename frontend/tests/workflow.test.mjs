import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { pickPreference, startBrowserFixture } from './support/browser-fixture.mjs';

let fixture, browser, baseURL;
before(async () => {
  fixture = await startBrowserFixture();
  ({ browser, baseURL } = fixture);
});
after(async () => { await fixture?.close(); });

test('keep separate message drafts when switching conversations and starting a new chat', async () => {
  const page = await browser.newPage();
  const prompts = ['EC2 và ECS khác nhau thế nào?', 'S3 là gì?'];
  const conversations = await Promise.all(prompts.map(async (text) => {
    const response = await fetch(`${baseURL}/api/v1/conversations`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text }),
    });
    assert.ok(response.ok);
    return response.json();
  }));
  try {
    await page.addInitScript(({ conversations, prompts }) => window === window.top && localStorage.setItem('iac-studio.runs', JSON.stringify({
      active: conversations[0].conversation_id,
      runs: conversations.map((conversation, index) => ({
        id: conversation.conversation_id, prompt: prompts[index], kind: 'conversation', status: 'READY',
      })),
    })), { conversations, prompts });
    await page.goto(baseURL + '/c/' + conversations[0].conversation_id);
    const composer = page.getByRole('textbox', { name: 'Nhập tin nhắn' });
    const newComposer = page.getByRole('textbox', { name: 'Write a message' });
    const history = page.getByRole('navigation', { name: 'Chat history' });
    await composer.fill('Draft for the compute conversation');
    await history.locator('.recent-run').and(page.getByTitle(prompts[1], { exact: true })).first().click();
    await composer.fill('Draft for the storage conversation');
    await page.getByRole('button', { name: 'New chat', exact: false }).click();
    await page.locator('.survey .delegate').click();
    await newComposer.fill('Draft for a new conversation');
    await history.locator('.recent-run').and(page.getByTitle(prompts[0], { exact: true })).first().click();
    assert.equal(await composer.inputValue(), 'Draft for the compute conversation');
    await history.locator('.recent-run').and(page.getByTitle(prompts[1], { exact: true })).first().click();
    assert.equal(await composer.inputValue(), 'Draft for the storage conversation');
    await page.getByRole('button', { name: 'New chat', exact: false }).click();
    await page.locator('.survey .delegate').click();
    assert.equal(await newComposer.inputValue(), 'Draft for a new conversation');

    await page.route('**/api/v1/conversations', (route) => route.abort(), { times: 1 });
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await page.getByRole('heading', { name: 'Temporarily unavailable', exact: true }).first().waitFor();
    await page.getByRole('button', { name: 'Try again', exact: true }).first().click();
    await page.locator('.layout[data-connection="ready"]').waitFor();
    assert.equal(await newComposer.inputValue(), 'Draft for a new conversation');
    await newComposer.fill('S3 là gì?');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await page.locator('.assistant-turn .message-body').waitFor();
    assert.equal(await composer.inputValue(), '');
    await page.getByRole('button', { name: 'New chat', exact: false }).click();
    await page.locator('.survey .delegate').click();
    assert.equal(await newComposer.inputValue(), '');
  } finally { await page.close(); }
});

test('clear previous source and architecture while another run loads', async () => {
  const examples = [
    'Tạo VPC 10.42.0.0/16 ở Singapore, subnet private 10.42.1.0/24 và EC2 t3.micro không public IP, không inbound hoặc NAT.',
    'Tạo S3 private ở Tokyo, bật versioning.',
  ];
  const runs = [];
  for (const text of examples) {
    const response = await fetch(`${baseURL}/api/v1/runs`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text }),
    });
    assert.ok(response.ok);
    let run = await response.json();
    const deadline = Date.now() + 20_000;
    while (run.status !== 'SUCCEEDED') {
      assert.ok(Date.now() < deadline, 'Generation timed out');
      assert.notEqual(run.status, 'FAILED');
      assert.notEqual(run.status, 'WAITING_FOR_INPUT');
      await new Promise((resolve) => setTimeout(resolve, 20));
      run = await (await fetch(`${baseURL}/api/v1/runs/${run.run_id}`)).json();
    }
    runs.push(run);
  }
  const page = await browser.newPage();
  let release;
  const held = new Promise((resolve) => { release = resolve; });
  try {
    await page.addInitScript(({ runs, examples }) => window === window.top && localStorage.setItem('iac-studio.runs', JSON.stringify({
      active: runs[0].run_id,
      runs: runs.map((run, index) => ({ id: run.run_id, prompt: examples[index], status: run.status })),
    })), { runs, examples });
    await page.goto(baseURL);
    const frame = page.frameLocator('iframe[title="AWS architecture canvas"]');
    await frame.getByText('Amazon EC2', { exact: true }).waitFor();
    await page.getByRole('button', { name: 'Source code', exact: true }).click();
    await page.locator('.code:visible').filter({ hasText: 'aws_instance' }).waitFor();
    const artifactPaths = Object.values(runs[1].artifacts);
    await page.route('**/api/**', async (route) => {
      if (artifactPaths.includes(new URL(route.request().url()).pathname)) await held;
      await route.continue();
    });
    const loading = page.waitForRequest((request) => new URL(request.url()).pathname === runs[1].artifacts['main.tf']);
    await page.getByRole('navigation', { name: 'Chat history' }).locator('.recent-run').and(page.getByTitle(examples[1], { exact: true })).first().click();
    await loading;
    await page.getByRole('button', { name: 'Source code', exact: true }).click();
    assert.equal(await page.getByRole('region', { name: 'Terraform source' }).locator('.code').count(), 0);
    await page.getByRole('button', { name: 'Architecture', exact: true }).click();
    assert.equal(await page.locator('iframe[title="AWS architecture canvas"]').count(), 0);
    release();
    await frame.getByText('Region: Tokyo', { exact: true }).waitFor();
    await page.getByLabel('Select resource').click();
    assert.deepEqual(await page.getByRole('listbox').getByRole('option').evaluateAll(options => options.map(option => option.dataset.value)),
      ['', 'region', 'aws_s3_bucket.app']);
    await page.keyboard.press('Escape');
    await page.getByRole('button', { name: 'Source code', exact: true }).click();
    await page.locator('.code:visible').filter({ hasText: 'aws_s3_bucket_versioning' }).waitFor();
    assert.doesNotMatch(await page.locator('.code:visible').innerText(), /resource "aws_instance"/);
  } finally { release(); await page.close(); }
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
    assert.equal(await page.locator('html').getAttribute('lang'), 'en');
    await page.getByRole('heading', { name: 'What do you want to build on AWS?' }).waitFor();
    assert.match(await page.title(), /^MAGI · /);
    await page.locator('.survey .delegate').click();

    // Hold the first request long enough to verify the in-chat activity indicator.
    let resume;
    const held = new Promise((resolve) => { resume = resolve; });
    await page.route('**/api/v1/conversations', async (route) => { await held; await route.continue(); }, { times: 1 });
    await page.getByRole('textbox', { name: 'Write a message' }).fill(
      'Tạo VPC 10.42.0.0/16, subnet private 10.42.1.0/24 và EC2 t3.micro không public IP, không inbound hoặc NAT. Thêm S3 private, bật versioning.',
    );
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    try { await page.locator('.thinking-dots').waitFor(); } finally { resume(); }
    await page.getByText('Bạn muốn đặt resource ở Region nào?', { exact: false }).waitFor();
    await page.reload();
    await page.getByText('Bạn muốn đặt resource ở Region nào?', { exact: false }).waitFor();
    await page.getByRole('textbox', { name: 'Câu trả lời của bạn' }).fill('Singapore');
    await page.getByRole('button', { name: 'Gửi', exact: true }).click();
    await page.getByRole('button', { name: /^(Create the code|Tạo code)$/ }).click();

    const canvas = page.frameLocator('iframe[title="AWS architecture canvas"]');
    await canvas.getByText('Region: Singapore', { exact: true }).waitFor();
    assert.equal(await canvas.getByText('Route table (0)', { exact: true }).count(), 0);
    await page.getByRole('button', { name: 'Details', exact: true }).click();
    await canvas.getByText('Route table (0)', { exact: true }).waitFor();
    await page.getByRole('button', { name: 'Zoom in' }).click();
    await page.getByRole('button', { name: 'Fit', exact: true }).click();
    await canvas.getByText('Amazon EC2', { exact: true }).waitFor();
    // Configuration is drawn only while Details is on.
    assert.equal(await canvas.getByText(/10\.42\.1\.0\/24|t3\.micro/).count(), 2);
    await page.getByRole('button', { name: 'Details', exact: true }).click();
    await canvas.getByText('Security group', { exact: true }).waitFor({ state: 'detached' });
    assert.equal(await canvas.getByText(/10\.42\.1\.0\/24|t3\.micro/).count(), 0);
    await page.getByRole('button', { name: 'Details', exact: true }).click();

    const inspector = page.getByRole('complementary', { name: 'Resource details' });
    await canvas.getByText('Security group', { exact: true }).click();
    await inspector.getByRole('heading', { name: 'Security group', exact: true }).waitFor();
    await page.locator('.resource-card[aria-current=true] .configure').click();
    await inspector.getByText('No inbound rules configured.', { exact: true }).waitFor();
    await inspector.getByText('No outbound rules configured.', { exact: true }).waitFor();
    await inspector.getByRole('button', { name: 'Code', exact: true }).click();
    const group = await inspector.locator('.source').innerText();
    assert.match(group, /ingress\s*= \[\]/);
    assert.match(group, /egress\s*= \[\]/);
    await inspector.getByRole('button', { name: 'Configuration', exact: true }).click();
    await inspector.getByRole('button', { name: 'Amazon EC2', exact: true }).click();
    await inspector.getByText('t3.micro', { exact: true }).waitFor();
    await page.locator('.resource-card[aria-current=true] .configure').click();
    assert.equal(await inspector.getByText('Public address (IPv4)', { exact: true }).locator('..').locator('dd').innerText(), 'Disabled');
    await inspector.getByRole('button', { name: 'Close resource details' }).click();
    assert.equal(await inspector.count(), 0);

    await canvas.getByText('VPC', { exact: true }).click();
    await page.locator('.resource-card[aria-current=true] .configure').click();
    await inspector.locator('input[aria-label="Address range (IPv4 CIDR)"][value="10.42.0.0/16"]').waitFor();
    await canvas.getByText('Private subnet', { exact: true }).click();
    await page.locator('.resource-card[aria-current=true] .configure').click();
    await inspector.locator('input[aria-label="Address range (IPv4 CIDR)"][value="10.42.1.0/24"]').waitFor();
    await canvas.getByText('Amazon S3', { exact: true }).click();
    await page.locator('.resource-card[aria-current=true] .configure').click();
    await inspector.getByText('AES256', { exact: true }).waitFor();
    await page.locator('.resource-card[aria-current=true] .resource-actions > button, .resource-inspector-head .resource-actions > button').click();
    await inspector.getByRole('button', { name: 'Ask about this', exact: true }).click();
    await page.locator('[popovertarget=downloads]').click();
    await page.getByText('Draw.io XML', { exact: true }).click();
    assert.match(await page.locator('.xml-source pre').innerText(), /<mxfile/);
    assert.match(await page.locator('.xml-source pre').innerText(), /magi-aws\.drawio\.v2/);

    await page.getByRole('button', { name: 'Source code', exact: true }).click();
    await page.getByRole('button', { name: 'Add to chat', exact: true }).click();
    assert.match(await page.locator('.code:visible').innerText(), /aws_s3_bucket_versioning/);
    await page.getByRole('button', { name: 'Checklist', exact: true }).click();
    await page.getByRole('button', { name: 'Add Requested bucket versioning to chat' }).click();
    assert.equal(await page.getByLabel('Ngữ cảnh đính kèm').locator('.context-chip').count(), 3);
    await page.getByRole('textbox', { name: 'Nhập tin nhắn' }).fill('What does this configuration verify?');
    const history = page.getByRole('navigation', { name: 'Chat history' });
    const chatTitle = await history.locator('button[aria-current="page"]').getAttribute('title');
    await page.getByRole('button', { name: 'New chat', exact: false }).click();
    assert.equal(await page.getByLabel('Attached context').count(), 0);
    await history.locator('.recent-run').and(page.getByTitle(chatTitle, { exact: true })).first().click();
    assert.equal(await page.getByRole('textbox', { name: 'Nhập tin nhắn' }).inputValue(), 'What does this configuration verify?');
    assert.equal(await page.getByLabel('Ngữ cảnh đính kèm').locator('.context-chip').count(), 3);
    await page.getByRole('button', { name: 'Gửi', exact: true }).click();
    await page.getByText('Hiện tại: đang giữ bản cũ của file.', { exact: false }).waitFor();
    assert.equal(await page.getByRole('textbox', { name: 'Nhập tin nhắn' }).inputValue(), '');
    assert.equal(await page.getByLabel('Ngữ cảnh đính kèm').count(), 0);
    const conversationId = await page.evaluate(() => JSON.parse(localStorage.getItem('iac-studio.runs')).active);
    const restored = page.waitForResponse(response =>
      new URL(response.url()).pathname === '/api/v1/conversations/' + conversationId && response.request().method() === 'GET');
    await page.reload();
    const response = await restored;
    assert.equal(response.status(), 200, 'Restoring the active conversation must succeed');
    await page.getByText('Hiện tại: đang giữ bản cũ của file.', { exact: false }).waitFor();

    await page.getByRole('button', { name: 'Monthly cost', exact: true }).click();
    await page.getByRole('heading', { name: 'Monthly cost estimate', exact: true }).waitFor();
    await page.getByText('Monthly cost not yet available', { exact: true }).waitFor();
    await page.getByRole('button', { name: /^Edit usage: aws_s3_bucket/ }).click();
    await page.getByLabel('Average S3 Standard storage GiB per bucket').fill('9');
    await page.getByRole('button', { name: 'Cancel', exact: true }).click();
    await page.getByRole('button', { name: /^Edit usage: aws_s3_bucket/ }).click();
    assert.notEqual(await page.getByLabel('Average S3 Standard storage GiB per bucket').inputValue(), '9', 'Cancel discards the edit');
    await page.getByLabel('Average S3 Standard storage GiB per bucket').fill('500');
    const recalculated = page.waitForResponse((response) => response.url().endsWith('/cost') && response.request().method() === 'POST');
    await page.getByRole('button', { name: 'Save and recalculate', exact: true }).click();
    assert.equal((await recalculated).status(), 200);
    await page.getByText('500 GB per month', { exact: true }).waitFor();
    await page.getByText('Price lookup is not configured.', { exact: false }).waitFor();
    assert.match(await page.locator('.cost-breakdown').innerText(), /500 GB per month/);
    assert.equal(await page.getByRole('link', { name: 'Open AWS Calculator' }).getAttribute('href'), 'https://calculator.aws/#/');
    await page.reload();
    await page.getByRole('button', { name: 'Monthly cost', exact: true }).click();
    await page.getByRole('button', { name: /^Edit usage: aws_s3_bucket/ }).click();
    await page.getByLabel('Average S3 Standard storage GiB per bucket').waitFor();
    assert.equal(await page.getByLabel('Average S3 Standard storage GiB per bucket').inputValue(), '500');
    await page.setViewportSize({ width: 390, height: 844 });
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth === innerWidth),
      JSON.stringify(await page.evaluate(() => [...document.querySelectorAll('body *')]
        .filter((element) => element.getBoundingClientRect().right > innerWidth + 1)
        .map((element) => ({ tag: element.tagName, class: element.className, right: element.getBoundingClientRect().right })).slice(0, 10))));
    await page.setViewportSize({ width: 1440, height: 900 });

    // A synthetic AWS price response verifies zero is shown as a price, while
    // unresolved lines stay unpriced. Backend SDK tests cover the AWS contract.
    await page.route('**/api/v1/runs/*/cost', async (route) => {
      const response = await route.fetch();
      const cost = await response.json();
      await route.fulfill({ response, json: { ...cost, status: 'PARTIAL', monthly_subtotal: '0',
        lines: cost.lines.map((line, index) => index === 0 ? { ...line, monthly_cost: '0', status: 'PRICED' } : line) } });
    });
    await page.getByRole('button', { name: 'Architecture', exact: true }).click();
    await page.getByRole('button', { name: 'Monthly cost', exact: true }).click();
    await page.getByRole('button', { name: 'Refresh estimate', exact: true }).click();
    await page.getByText('$0.00 / month', { exact: true }).waitFor();
    assert.ok(await page.getByText('Not priced', { exact: true }).count() > 0);

    const downloaded = page.waitForEvent('download');
    await page.locator('[popovertarget=downloads]').click();
    await page.getByRole('link', { name: 'Download Terraform ZIP' }).click();
    assert.equal((await downloaded).suggestedFilename(), 'terraform.zip');
    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByRole('navigation', { name: 'Main panels' }).getByRole('button', { name: 'Results', exact: true }).click();
    await page.getByRole('button', { name: 'Architecture', exact: true }).click();
    await page.getByRole('button', { name: 'Details', exact: true }).click();
    await canvas.getByText('Security group', { exact: true }).click();
    await page.locator('.resource-card[aria-current=true] .configure').click();
    await inspector.getByText('No inbound rules configured.', { exact: true }).waitFor();
    assert.ok(await inspector.evaluate((panel) => panel.scrollWidth <= panel.clientWidth));
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth === innerWidth));
    assert.deepEqual(externalRequests, []);
    assert.deepEqual(browserErrors, []);
  } finally {
    await page.close();
  }
});

test('welcome prompts, quick guide, and mobile navigation preserve the message draft', async () => {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
  try {
    await page.goto(baseURL);
    await page.getByRole('button', { name: "Skip, I'll type" }).click();
    await page.getByRole('button', { name: 'Private S3 storage', exact: false }).click();
    const composer = page.getByRole('textbox', { name: 'Write a message' });
    assert.equal(await composer.inputValue(), 'Create a private S3 bucket with versioning.');
    assert.equal(await composer.evaluate((element) => element === document.activeElement), true);
    assert.equal(await page.getByRole('log', { name: 'Conversation' }).locator('.chat-turn').count(), 0);
    await page.locator('[popovertarget=settings]').click();
    await page.getByRole('button', { name: 'Open quick guide', exact: true }).click();
    await page.getByRole('dialog', { name: 'How to use this app' }).waitFor();
    await page.keyboard.press('Escape');
    assert.equal(await page.getByRole('dialog').count(), 0);

    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByRole('button', { name: 'Open navigation', exact: true }).click();
    await page.getByRole('dialog', { name: 'Recent chats' }).waitFor();
    await page.keyboard.press('Escape');
    assert.equal(await page.getByRole('button', { name: 'Open navigation' }).getAttribute('aria-expanded'), 'false');
    assert.equal(await page.locator('.mobile-panels, .result').count(), 0);
    assert.equal(await composer.inputValue(), 'Create a private S3 bucket with versioning.');
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
    await page.getByRole('button', { name: 'Web server infrastructure', exact: false }).click();
    assert.equal(await composer.inputValue(), 'Create a server to run my website.');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await page.getByText('Where should the website server run', { exact: false }).waitFor();
  } finally { await page.close(); }
});

test('continue broader AWS design advice without falsely generating unsupported infrastructure', async () => {
  const page = await browser.newPage();
  try {
    await page.goto(baseURL);
    await page.locator('.survey .delegate').click();
    await page.getByRole('textbox', { name: 'Write a message' }).fill('Create S3 and DynamoDB for Terraform state.');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await page.getByText('This is design planning, not complete Terraform or a deployment.', { exact: false }).waitFor();
    await page.locator('[popovertarget=settings]').click();
    await page.getByRole('button', { name: 'Conversation context', exact: true }).click();
    assert.equal(await page.locator('.memory-goal').innerText(), 'Create S3 and DynamoDB for Terraform state.');
    await page.keyboard.press('Escape');
    assert.equal(await page.getByRole('link', { name: 'Download Terraform ZIP', includeHidden: true }).count(), 0);
  } finally {
    await page.close();
  }
});

test('answer an options question without consuming the pending generation answer', async () => {
  const page = await browser.newPage();
  try {
    await page.goto(baseURL);
    await page.locator('.survey .delegate').click();
    await page.getByRole('textbox', { name: 'Write a message' }).fill('EC2 và ECS khác nhau thế nào?');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await page.getByText('giúp chạy ứng dụng đóng gói thành container', { exact: false }).waitFor();
    for (const [name, service] of [['EC2', 'AWSEC2'], ['ECS', 'AmazonECS']]) {
      const href = await page.getByRole('link', { name, exact: true }).getAttribute('href');
      assert.ok(href.startsWith('https://docs.aws.amazon.com/' + service + '/'));
    }
    assert.equal(await page.getByRole('link', { name: 'Download Terraform ZIP', includeHidden: true }).count(), 0);
    await page.getByRole('textbox', { name: 'Nhập tin nhắn' }).fill('Tạo S3 private.');
    await page.getByRole('button', { name: 'Gửi', exact: true }).click();
    await page.getByText('Bạn muốn đặt resource ở Region nào?', { exact: false }).waitFor();
    await page.getByRole('textbox', { name: 'Câu trả lời của bạn' }).fill('AWS region là gì?');
    await page.getByRole('button', { name: 'Gửi', exact: true }).click();
    await page.getByText('khu vực địa lý nơi AWS đặt máy', { exact: false }).waitFor();
    await page.reload();
    await page.getByRole('textbox', { name: 'Câu trả lời của bạn' }).fill('Singapore');
    await page.getByRole('button', { name: 'Gửi', exact: true }).click();
    await page.getByRole('button', { name: /^(Create the code|Tạo code)$/ }).click();
    await page.locator('[popovertarget=downloads]').click();
    await page.getByRole('link', { name: 'Download Terraform ZIP' }).waitFor();
  } finally { await page.close(); }
});

test('assist a website request through clarification to a real public server package', async () => {
  const page = await browser.newPage();
  try {
    await page.goto(baseURL);
    await page.locator('.survey .delegate').click();
    await page.getByRole('textbox', { name: 'Write a message' }).fill('gio toi muon co 1 cai server de chay cai website cua toi');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await page.getByText('Khách của bạn chủ yếu ở đâu?', { exact: false }).waitFor();
    assert.equal(await page.getByText('UNSUPPORTED_REQUIREMENT', { exact: true }).count(), 0);
    await page.getByRole('textbox', { name: 'Câu trả lời của bạn' }).fill('Website giới thiệu công ty dùng Node.js');
    await page.getByRole('button', { name: 'Gửi', exact: true }).click();
    await page.locator(".survey").getByText('Khách của bạn chủ yếu ở đâu', { exact: false }).waitFor();
    await page.reload();
    await page.getByRole('radio', { name: /Singapore/ }).click();
    await page.locator(".survey").getByText('Mỗi ngày có khoảng bao nhiêu người dùng?', { exact: false }).waitFor();
    await page.getByRole('textbox', { name: 'Câu trả lời của bạn' }).fill('t3.micro và t3.small khác nhau thế nào?');
    await page.getByRole('button', { name: 'Gửi', exact: true }).click();
    await page.getByText('chọn xong báo mình', { exact: false }).waitFor();
    await page.getByRole('radio', { name: /Vài trăm đến vài nghìn/ }).click();
    await page.locator(".survey").getByText('Bạn đã viết trang web đến đâu', { exact: false }).waitFor();
    await page.getByRole('radio', { name: /^Chưa có gói chạy sẵn/ }).click();
    await page.getByRole('button', { name: 'Gửi câu trả lời' }).click();
    await page.getByRole('button', { name: /^(Create the code|Tạo code)$/ }).click();
    await page.getByText('Chưa có gì được tạo trên AWS đâu.', { exact: false }).waitFor();
    await page.locator('[popovertarget=downloads]').click();
    await page.getByRole('link', { name: 'Download Terraform ZIP' }).waitFor();
    await page.getByRole('button', { name: 'Source code', exact: true }).click();
    const source = await page.locator('.code:visible').innerText();
    assert.match(source, /aws_internet_gateway/);
    assert.match(source, /associate_public_ip_address\s*= true/);
    assert.match(source, /AmazonSSMManagedInstanceCore/);
    await page.getByRole('button', { name: 'Architecture', exact: true }).click();
    const canvas = page.frameLocator('iframe[title="AWS architecture canvas"]');
    await canvas.getByText('Public subnet', { exact: true }).waitFor();
    await canvas.getByText('Internet gateway', { exact: true }).waitFor();
    await page.reload();
    await page.locator('.choices summary').last().click();
    await page.locator('.choices').last().getByText('t3.small', { exact: true }).waitFor();
  } finally { await page.close(); }
});

test('reply language follows user messages across UI fallback, reload, advice and errors', async () => {
  const page = await browser.newPage({ locale: 'en-US', viewport: { width: 390, height: 844 }, colorScheme: 'dark' });
  try {
    await page.addInitScript(() => window === window.top && localStorage.setItem('magi.language', 'vi'));
    await page.goto(baseURL);
    await page.locator('.survey .delegate').click();
    async function send(text, expected) {
      const box = page.locator('textarea:visible');
      await box.fill(text);
      await box.press('Enter');
      await page.locator('.assistant-turn .message-body').filter({ hasText: expected }).last().waitFor();
    }
    const box = page.locator('textarea:visible');
    await box.fill('Create S3. GEMINI_API_KEY=example-secret-value');
    await box.press('Enter');
    await page.getByRole('alert').filter({ hasText: 'Please remove any passwords or API keys' }).waitFor();
    await send('AWS', 'Bạn muốn đạt kết quả gì với “AWS”');
    await send('Create a private S3 bucket', 'Which AWS region should I use?');
    await send('S3 la gi?', 'a place on AWS to keep files');
    await page.reload();
    await page.getByRole('button', { name: 'Tokyo (ap-northeast-1)', exact: true }).click();
    await page.getByRole('button', { name: /^(Create the code|Tạo code)$/ }).click();
    await page.getByText('I wrote the code for Amazon S3 in Tokyo (ap-northeast-1).', { exact: false }).waitFor();
    await page.getByText('Which AWS region should I use?', { exact: false }).waitFor();
    await send('What is S3?', 'a place on AWS to keep files');
    await send('Create a new separate package for S3 public', 'The current AWS catalog');
    await send('Trả lời bằng tiếng Việt. Tạo một bộ mới riêng cho S3 public', 'chưa hỗ trợ: S3 công khai');
    assert.equal(await page.locator('.error-code').filter({ hasText: 'UNSUPPORTED_REQUIREMENT' }).count(), 2);
    assert.equal(await page.locator('html').getAttribute('lang'), 'vi');
  } finally { await page.close(); }
});

test('imported Terraform counts nodes in the project card and assistant reply', async () => {
  const page = await browser.newPage();
  try {
    await page.goto(baseURL);
    await page.locator('.survey .delegate').click();
    const vpc = 'resource "aws_vpc" "main" { cidr_block = "10.0.0.0/16" }';
    for (const [source, count] of [[vpc, '1 node'], [vpc + '\nresource "aws_subnet" "app" { vpc_id = aws_vpc.main.id }', '2 nodes']]) {
      await page.getByRole('textbox', { name: 'Write a message' }).fill('Read this Terraform:\n```hcl\n' + source + '\n```');
      await page.getByRole('button', { name: 'Send', exact: true }).click();
      const card = page.getByRole('region', { name: 'Imported Terraform project' });
      await card.getByText(new RegExp('^' + count[0] + ' ')).waitFor();
      assert.ok((await card.innerText()).includes(count + ' · '));
      assert.ok((await page.getByRole('log').innerText()).includes(count + ','));
      await pickPreference(page.getByRole('group', { name: 'Interface language' }), 'vi');
      assert.ok((await page.getByLabel('Dự án Terraform đã nhập').innerText()).includes(count[0] + ' nút · '));
      await pickPreference(page.getByRole('group', { name: 'Ngôn ngữ giao diện' }), 'en');
    }
  } finally { await page.close(); }
});

test('an idea typed before signing in starts the first conversation once', async () => {
  const page = await browser.newPage();
  const sent = [];
  page.on('request', request => {
    if (request.method() === 'POST' && request.url().endsWith('/api/v1/conversations')) sent.push(request.postDataJSON().text);
  });
  try {
    await page.goto(baseURL + '/assets/theme.js');
    await page.evaluate(() => sessionStorage.setItem('magi.first-prompt', JSON.stringify({ text: 'S3 là gì?', at: Date.now() })));
    await page.goto(baseURL);
    await page.waitForURL(/\/c\/[a-f0-9]+$/);
    await page.getByText('S3 là gì?', { exact: true }).first().waitFor();
    const oldURL = page.url();
    await page.goto(baseURL);
    await page.getByRole('navigation', { name: 'Chat history' }).waitFor();
    assert.deepEqual(sent, ['S3 là gì?']);
    assert.equal(await page.evaluate(() => sessionStorage.getItem('magi.first-prompt')), null);

    await page.evaluate(() => sessionStorage.setItem('magi.first-prompt', JSON.stringify({ text: 'What is EC2?', at: Date.now() })));
    await page.goto(oldURL);
    await page.waitForURL(url => url.href !== oldURL && /^\/c\/[a-f0-9]+$/.test(url.pathname));
    await page.getByRole('log').getByText('What is EC2?', { exact: true }).waitFor();
    assert.equal(await page.evaluate(() => sessionStorage.getItem('magi.first-prompt')), null);
    await page.goto(oldURL);
    await page.getByRole('log').getByText('S3 là gì?', { exact: true }).waitFor();
    assert.equal(await page.getByRole('log').getByText('What is EC2?').count(), 0);
    await page.getByRole('button', { name: 'New chat', exact: true }).click();
    await page.locator('.survey .delegate').waitFor();
    assert.deepEqual(sent, ['S3 là gì?', 'What is EC2?']);
  } finally { await page.close(); }
});
