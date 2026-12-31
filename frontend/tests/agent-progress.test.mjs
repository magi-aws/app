import assert from 'node:assert/strict';
import test from 'node:test';
import { startBrowserFixture } from './support/browser-fixture.mjs';

test('the chat keeps each question, and the agents show their steps', { timeout: 60_000 }, async (t) => {
  const fixture = await startBrowserFixture({ mode: 'http' });
  t.after(fixture.close);
  const page = await fixture.browser.newPage();
  page.setDefaultTimeout(15_000);
  await page.addInitScript(() => localStorage.setItem('magi.language', 'vi'));
  await page.goto(fixture.baseURL);
  await page.locator('.survey .delegate').click();
  const box = page.locator('textarea:visible');
  await box.fill('muốn làm game realtime');
  await box.press('Enter');
  await page.getByText('Server khác chạy thay ngay').click();
  await page.locator('.app-questions .button.primary').click();
  const asked = page.locator('.asked');
  await asked.waitFor();
  assert.match(await asked.innerText(), /Khi server bị lỗi.*Chờ sửa xong, rẻ hơn/s);
  assert.match(await asked.locator('[data-chosen]').innerText(), /Server khác chạy thay ngay/);
  assert.match(await page.locator('.evidence').innerText(), /100 người mỗi ngày.*2 × EC2 t3\.micro/s);

  // Hold the run in the middle to see the live panel.
  let held = true;
  await page.route('**/api/v1/conversations/*', async route => {
    const response = await route.fetch();
    const body = await response.json();
    if (held && body.run?.activity) {
      Object.assign(body.run, { status: 'VALIDATING', stage: 'VALIDATING', draft_source: 'resource "aws_vpc" "main" {\n}\n', artifacts: undefined,
        activity: body.run.activity.filter(row => ['Planner', 'Writer'].includes(row.agent)) });
    }
    await route.fulfill({ response, json: body });
  });
  await page.getByRole('button', { name: 'Tạo code', exact: true }).click();
  const flow = page.locator('.agent-flow');
  await flow.locator('[data-state=active]').getByText('Reviewer').waitFor();
  assert.equal(await flow.locator('[data-state=done]').count(), 2);
  await page.locator('.agent-code').getByText('resource "aws_vpc"').waitFor();
  held = false;
  await page.locator('.tabs').getByRole('button', { name: 'Agent' }).click();
  assert.match(await page.locator('.agent-feed').innerText(), /Suy luận.*Viết code.*Kiểm tra.*Vẽ sơ đồ/s);
  assert.equal(await flow.locator('[data-state=done]').count(), 4);
});
