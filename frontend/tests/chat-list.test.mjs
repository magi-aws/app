import { openSettings } from './support/browser-fixture.mjs';
import assert from 'node:assert/strict';
import test from 'node:test';
import { build } from 'esbuild';

const bundle = await build({ entryPoints: [new URL('../src/lib/chat-list.ts', import.meta.url).pathname], bundle: true, write: false, format: 'esm' });
const { chatTitle, groupChats, chatTime } = await import('data:text/javascript;base64,' + Buffer.from(bundle.outputFiles[0].text).toString('base64'));

test('chat names say what the chat is about', () => {
  for (const [prompt, expected] of [
    ['Tạo bucket S3 riêng tư ở Singapore', 'Bucket S3 riêng tư · Singapore'],
    ['Tạo website trên EC2 ở Singapore', 'Website trên EC2 · Singapore'],
    ['Create a website on EC2 in Singapore', 'Website on EC2 · Singapore'],
    ['mình muốn làm web giới thiệu quán cà phê ở Sài Gòn, khách chỉ xem menu', 'Web giới thiệu quán cà phê ở Sài Gòn'],
    ['Tôi cần một website giới thiệu công ty chạy trên máy chủ ở Singapore', 'Website giới thiệu công ty chạy trên máy… · Singapore'],
    ['Kho lưu file · Chỉ mình tôi · Không cần · Nhật Bản', 'Kho lưu file'],
    ['App hoặc cửa hàng online', 'App hoặc cửa hàng online'],
    ['Tạo', 'Tạo'],
    ['Tạo web Node.js ở Tokyo', 'Web Node.js · Tokyo'],
    ['VPC 10.20.0.0/16', 'VPC 10.20.0.0/16'],
    ['EC2 t3.micro.', 'EC2 t3.micro'],
  ]) assert.equal(chatTitle({ prompt }), expected);
  assert.equal(chatTitle({ prompt: 'Tạo S3', title: 'Kho ảnh' }), 'Kho ảnh');
});

test('chats are grouped by day', () => {
  const now = new Date(2026, 11, 30, 9, 0);
  const at = (day, hour) => ({ id: `${day}-${hour}`, updated_at: new Date(2026, 11, day, hour).toISOString() });
  const groups = groupChats([{ id: 'new' }, at(30, 1), at(29, 23), at(25, 8), at(2, 8)], now);
  assert.deepEqual(groups.map(group => [group.label, group.runs.map(run => run.id)]), [
    ['Today', ['new', '30-1']], ['Yesterday', ['29-23']], ['Last 7 days', ['25-8']], ['Older', ['2-8']]]);
  assert.equal(chatTime(at(30, 1), 'vi', now), '01:00');
  assert.equal(chatTime(at(2, 8), 'vi', now), '2/12');
  assert.equal(chatTime({ id: 'new' }, 'vi', now), '');
});

test('long messages remain editable and a new design is named immediately', async t => {
  const { startBrowserFixture } = await import('./support/browser-fixture.mjs');
  const fixture = await startBrowserFixture();
  t.after(() => fixture.close());
  const page = await fixture.browser.newPage({ locale: 'en' });
  page.setDefaultTimeout(10000);
  await page.goto(fixture.baseURL);
  await page.locator('.survey .delegate').click();
  const input = page.locator('#message');
  const text = 'a'.repeat(8000) + '😄😄';
  await input.fill(text);
  assert.equal(await input.inputValue(), text);
  assert.match(await page.getByRole('alert').innerText(), /2 characters over/);
  assert.ok(await page.locator('.send-button').isDisabled());
  await input.press('Enter');
  assert.equal(await input.inputValue(), text);
  await input.fill('Create a private S3 bucket in Tokyo');
  await input.press('Enter');
  await page.locator('.design-card').waitFor();
  assert.match(await page.locator('h1').innerText(), /S3.*Tokyo/);
  assert.ok(await page.getByText(/Private S3 bucket/).count() >= 2);
  await openSettings(page);
  await page.getByRole('button', { name: 'Tiếng Việt', exact: true }).click();
  await page.locator('.account-back').click();
  await page.locator('.suggestions').getByText('Is it safe?').waitFor();
  assert.doesNotMatch(await page.locator('.suggestions').innerText(), /tháng|an toàn/);
});

test('a load balancer design keeps its name after code generation', async t => {
  const { startBrowserFixture } = await import('./support/browser-fixture.mjs');
  const fixture = await startBrowserFixture();
  t.after(() => fixture.close());
  const page = await fixture.browser.newPage({ locale: 'en' });
  page.setDefaultTimeout(15000);
  await page.goto(fixture.baseURL);
  const idea = page.locator('.survey input').first();
  await idea.fill('Public ALB with two private EC2 in 2 zones and RDS PostgreSQL in Singapore');
  await idea.press('Enter');
  const card = page.locator('.design-card');
  await card.waitFor();
  assert.doesNotMatch(await card.innerText(), /Terraform only/);
  assert.equal(await card.getByRole('button', { name: 'CloudFormation', exact: true }).isEnabled(), true);
  assert.doesNotMatch(await card.innerText(), /HTTP 80 →/);
  await card.locator('summary').click();
  assert.match(await card.innerText(), /HTTP 80 →/);
  await card.getByRole('button', { name: 'Create the code' }).click();
  await page.locator('.result[data-status=SUCCEEDED]').waitFor();
  assert.match(await page.locator('h1').innerText(), /ALB.*Singapore/);
  await page.getByText(/No AWS resources were created/).first().waitFor();
});
