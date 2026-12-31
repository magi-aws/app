import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { startBrowserFixture } from './support/browser-fixture.mjs';

let fixture;
before(async () => { fixture = await startBrowserFixture(); });
after(async () => { await fixture?.close(); });
const button = (page, name) => page.getByRole('button', { name, exact: true });
const focus = page => page.evaluate(() => window.dispatchEvent(new Event('focus')));

async function checkMessageLayout(dialog) {
  const rows = await dialog.getByRole('article').evaluateAll(items =>
    items.map(item => item.getBoundingClientRect().toJSON()));
  assert.ok(rows.length >= 2, 'Need multiple messages to verify stacking');
  for (let i = 1; i < rows.length; i++) {
    assert.ok(rows[i].top >= rows[i - 1].bottom, 'Messages must stack vertically');
  }
  const headings = await dialog.getByRole('heading').evaluateAll(elements => elements.map(el => {
    const range = document.createRange();
    range.selectNodeContents(el);
    return range.getClientRects().length;
  }));
  assert.ok(headings.length && headings.every(lines => lines === 1), 'Headings must fit on one line');
}

async function readable(locator) {
  await locator.waitFor();
  const contrast = await locator.evaluate(element => {
    function luminance(rgb) {
      const [r, g, b] = rgb.match(/\d+/g).map(n => Number(n) / 255)
        .map(v => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4);
      return r * .2126 + g * .7152 + b * .0722;
    }
    let surface = element;
    while (getComputedStyle(surface).backgroundColor === 'rgba(0, 0, 0, 0)') surface = surface.parentElement;
    const foreground = luminance(getComputedStyle(element).color);
    const background = luminance(getComputedStyle(surface).backgroundColor);
    return (Math.max(foreground, background) + .05) / (Math.min(foreground, background) + .05);
  });
  assert.ok(contrast >= 4.5, 'Text contrast ' + contrast);
}

test('feedback, admin reply, confirmed announcements and read receipts across ports', async () => {
  const context = await fixture.browser.newContext({ viewport: { width: 1440, height: 960 } });
  try {
    const page = await context.newPage();
    await page.goto(fixture.baseURL);
    await page.locator('.survey .delegate').click();
    await page.getByRole('textbox', { name: 'Write a message' }).fill('Create a private S3 bucket.');
    await button(page, 'Send').click();
    await page.getByRole('textbox', { name: 'Your answer', exact: true }).waitFor();
    await button(page, 'Help & feedback').click();
    const dialog = page.getByRole('dialog');
    const attach = dialog.getByLabel("Attach this conversation's link");
    assert.equal(await attach.isChecked(), false);
    await attach.check();
    await button(dialog, 'Question').click();
    const message = '<b>What next?</b> https://example.test';
    await dialog.getByLabel('Message', { exact: true }).fill(message);
    await button(dialog, 'Send').click();
    await dialog.getByText('Message sent.').waitFor();
    await dialog.getByText(message, { exact: true }).waitFor();
    assert.equal(await dialog.locator('a,b').count(), 0);
    await button(dialog, 'Idea').click();
    await dialog.getByLabel('Message', { exact: true }).fill('Export the cost table.');
    await button(dialog, 'Send').click();
    await dialog.getByRole('article').filter({ hasText: 'Export the cost table.' }).waitFor();
    await dialog.getByRole('article').nth(1).waitFor();
    await checkMessageLayout(dialog);
    await page.keyboard.press('Escape');
    await dialog.waitFor({ state: 'hidden' });

    const admin = await context.newPage();
    await admin.goto(fixture.adminURL + '/#/feedback');
    await admin.getByLabel('Type', { exact: true }).selectOption('question');
    await admin.getByRole('button', { name: /What next/ }).click();
    await admin.getByText(/Chat session ID/).waitFor();
    const toolbar = await admin.locator('.support-toolbar').boundingBox();
    const list = await admin.locator('.support-columns section').boundingBox();
    assert.ok(toolbar.y + toolbar.height <= list.y, 'Filters must sit above the inbox list');
    await admin.getByLabel('Reply', { exact: true }).fill('Choose a region.');
    await button(admin, 'Send reply').click();
    await admin.getByText('Choose a region.', { exact: true }).waitFor();
    await button(admin, 'Close').click();
    await button(admin, 'Reopen').click();
    await button(admin, 'Send reply').waitFor();

    await button(admin, 'Notifications').click();
    await admin.getByLabel('Title', { exact: true }).fill('Update');
    await admin.getByLabel('Notification message', { exact: true }).fill('New regions');
    await admin.getByLabel('Audience').selectOption('one');
    await admin.getByLabel('Recipient').selectOption('local');
    await button(admin, 'Preview').click();
    await admin.getByText('New regions', { exact: true }).waitFor();
    assert.deepEqual((await (await page.request.get(fixture.baseURL + '/api/v1/notifications')).json()).unread, 1);
    await button(admin, 'Confirm send').click();
    await admin.getByText(/Read by 0/).waitFor();

    await page.bringToFront();
    await focus(page);
    await button(page, 'Notifications, 2 unread').click();
    assert.equal(await dialog.locator('.support-item strong').first().innerText(), 'Update');
    await checkMessageLayout(dialog);
    const bell = await page.locator('.support-bell').boundingBox();
    const panel = await dialog.boundingBox();
    assert.ok(panel.y >= bell.y + bell.height, 'Panel must open below the bell');
    assert.ok(Math.abs(panel.x + panel.width - bell.x - bell.width) < 1, 'Panel must align with the bell');
    await dialog.getByRole('button', { name: /Admin reply/ }).click();
    assert.equal(await dialog.getByRole('button', { name: /Admin reply/ }).getAttribute('aria-expanded'), 'true');
    await dialog.getByText('Choose a region.', { exact: true }).waitFor();
    await page.locator('[aria-label="Notifications, 1 unread"]').waitFor();
    await button(dialog, 'Mark all read').click();
    await page.locator('[aria-label="Notifications, 0 unread"]').waitFor();
    await page.keyboard.press('Escape');
    await button(page, 'Help & feedback').click();
    await dialog.getByText(/Answered/).waitFor();
    await dialog.getByText('Choose a region.', { exact: true }).waitFor();
    await page.keyboard.press('Escape');
    await button(admin, 'Refresh').click();
    await admin.getByText(/Read by 1/).waitFor();
    await button(admin, 'Withdraw').click();
    await admin.getByText('Withdrawn', { exact: true }).waitFor();
    await button(page, 'Notifications, 0 unread').click();
    await dialog.getByText('Update', { exact: true }).waitFor({ state: 'hidden' });
    await page.mouse.click(400, 100);
    await dialog.waitFor({ state: 'hidden' });
    await page.locator('.support-bell:focus').waitFor();
  } finally { await context.close(); }
});

test('Vietnamese support controls and readable dark surfaces on both apps', async () => {
  const page = await fixture.browser.newPage();
  try {
    await page.addInitScript(() => {
      localStorage.setItem('magi.language', 'vi');
      localStorage.setItem('magi.theme', 'dark');
    });
    await page.goto(fixture.baseURL);
    await button(page, 'Trợ giúp & góp ý').click();
    await page.locator('html[data-theme=dark]').waitFor();
    const dialog = page.getByRole('dialog');
    assert.deepEqual(await dialog.getByRole('group').getByRole('button').allTextContents(), ['Báo lỗi', 'Góp ý', 'Câu hỏi']);
    await readable(dialog.locator('textarea'));
    await readable(button(dialog, 'Báo lỗi'));
    await readable(dialog.getByText('Tin nhắn của bạn'));
    await page.keyboard.press('Escape');
    await page.getByRole('button', { name: /^Thông báo,/ }).click();
    await button(dialog, 'Đánh dấu đã đọc hết').waitFor();
    await page.goto(fixture.adminURL + '/#/notifications');
    await readable(page.getByRole('heading', { name: 'Gửi thông báo' }));
    await readable(page.getByLabel('Nội dung thông báo', { exact: true }));
    await button(page, 'Hộp thư góp ý').click();
    await readable(page.getByLabel('Trạng thái', { exact: true }));
  } finally { await page.close(); }
});

test('bell refreshes every minute while visible, resumes on focus and pauses while hidden', async () => {
  const page = await fixture.browser.newPage();
  try {
    await page.clock.install({ time: new Date('2026-01-01T10:00:00Z') });
    await page.clock.pauseAt(new Date('2026-01-01T10:01:00Z'));
    await page.addInitScript(() => {
      window.bellRequests = 0;
      const original = window.fetch;
      window.fetch = (...args) => {
        if (String(args[0]).startsWith('/api/v1/notifications?')) window.bellRequests++;
        return original(...args);
      };
    });
    const count = () => page.evaluate(() => window.bellRequests);
    const hide = hidden => page.evaluate(value => {
      Object.defineProperty(document, 'hidden', { configurable: true, value });
      document.dispatchEvent(new Event('visibilitychange'));
    }, hidden);
    const loaded = page.waitForResponse(response => response.url().includes('/api/v1/notifications?'));
    await page.goto(fixture.baseURL);
    await loaded;
    const initial = await count();
    await page.clock.fastForward(59999);
    assert.equal(await count(), initial);
    await page.clock.fastForward(1);
    assert.equal(await count(), initial + 1);
    await hide(true);
    await page.clock.fastForward(120000);
    await focus(page);
    assert.equal(await count(), initial + 1);
    await hide(false);
    assert.equal(await count(), initial + 2);
    await focus(page);
    assert.equal(await count(), initial + 3);
  } finally { await page.close(); }
});
