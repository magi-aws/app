import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { mkdir } from 'node:fs/promises';
import { startBrowserFixture } from './support/browser-fixture.mjs';

let fixture;
before(async () => { fixture = await startBrowserFixture({ demo: true }); });
after(async () => { await fixture?.close(); });

async function openConsole(options = {}) {
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce', ...options });
  await page.addInitScript(() => { if (window !== window.top) return; localStorage.setItem('magi.language', 'en'); localStorage.setItem('magi.theme', 'light'); });
  await page.goto(fixture.baseURL + '/?demo=console');
  await page.getByRole('heading', { name: 'Projects', exact: true }).waitFor();
  return page;
}

test('console command search opens projects and pages with keyboard navigation and restores focus', async () => {
  const page = await openConsole();
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('console', message => { if (message.type() === 'error' || message.text().includes('Missing `Description`')) errors.push(message.text()); });
  try {
    const filter = page.getByPlaceholder('Search projects...', { exact: true });
    await filter.fill('preserve/');
    assert.equal(await page.getByRole('dialog').count(), 0);
    await filter.press('Control+k');
    const dialog = page.getByRole('dialog', { name: 'Quick search', exact: true });
    const search = dialog.getByRole('combobox', { name: 'Search projects, pages and actions', exact: true });
    await search.press('End');
    await dialog.getByRole('option', { name: 'Switch to dark mode', selected: true, exact: true }).waitFor();
    await search.press('Home');
    await dialog.getByRole('option', { name: /Storefront Platform/, selected: true }).waitFor();
    await mkdir('../.iac-agent/uiarc', { recursive: true });
    await page.screenshot({ path: '../.iac-agent/uiarc/desktop-search-light-en.png' });
    await search.fill('zzzz-nothing-matches');
    await dialog.getByText('No results for “zzzz-nothing-matches”', { exact: true }).waitFor();
    await search.press('Escape');
    await dialog.waitFor({ state: 'hidden' });
    await page.waitForFunction(() => document.activeElement?.getAttribute('placeholder') === 'Search projects...');
    assert.equal(await filter.inputValue(), 'preserve/');
    await filter.fill('');
    await page.getByRole('button', { name: 'Quick search', exact: true }).click();
    await search.fill('payments-api');
    await dialog.getByRole('option', { name: /Payments API/ }).waitFor();
    await search.press('Enter');
    await page.getByRole('heading', { name: 'Overview', exact: true }).waitFor();
    await page.getByRole('complementary').getByText('Payments API', { exact: true }).waitFor();
    await page.keyboard.press('Control+k');
    await search.fill('metrics');
    await search.press('Enter');
    await page.getByRole('heading', { name: 'Metrics', exact: true }).waitFor();
    await page.getByRole('button', { name: 'Quick search', exact: true }).click();
    await search.waitFor();
    await page.mouse.click(10, 10);
    await dialog.waitFor({ state: 'hidden' });
    assert.deepEqual(errors, []);
  } finally { await page.close(); }
});

test('project dialog traps focus, cancels cleanly and creates a project with its chosen region and dismissible feedback', async () => {
  const page = await openConsole();
  try {
    const trigger = page.getByRole('button', { name: 'Create project', exact: true });
    await trigger.click();
    const dialog = page.getByRole('dialog', { name: 'Create project', exact: true });
    await dialog.getByRole('textbox', { name: 'Project name', exact: true }).waitFor();
    await page.keyboard.press('Shift+Tab');
    await page.keyboard.press('Shift+Tab');
    assert.equal(await page.evaluate(() => Boolean(document.activeElement?.closest('[role="dialog"]'))), true);
    await page.keyboard.press('Escape');
    await dialog.waitFor({ state: 'hidden' });
    await page.waitForFunction(() => document.activeElement?.textContent?.trim() === 'Create project');
    await trigger.click();
    await dialog.getByRole('textbox', { name: 'Project name' }).fill('Cổng khách hàng');
    await dialog.getByRole('combobox', { name: 'Default region' }).selectOption('eu-west-1');
    await dialog.getByRole('button', { name: 'Create project', exact: true }).click();
    await dialog.waitFor({ state: 'hidden' });
    await page.getByRole('heading', { name: 'Overview', exact: true }).waitFor();
    await page.getByRole('status').filter({ hasText: 'Project created in demo workspace' }).waitFor();
    await page.getByRole('button', { name: 'Dismiss notification', exact: true }).click();
    await page.getByText('Project created in demo workspace', { exact: true }).waitFor({ state: 'hidden' });
    await page.getByRole('button', { name: 'Back to workspace', exact: true }).click();
    const card = page.getByRole('article').filter({ has: page.getByRole('heading', { name: 'Cổng khách hàng', exact: true }) });
    await card.getByText('eu-west-1', { exact: true }).waitFor();
    await card.getByText('cong-khach-hang', { exact: true }).waitFor();

    // An action selected in one modal must transfer focus into the next modal.
    await page.keyboard.press('Control+k');
    const search = page.getByRole('combobox', { name: 'Search projects, pages and actions' });
    await search.fill('Create project');
    await search.press('Enter');
    await dialog.getByRole('textbox', { name: 'Project name' }).waitFor();
    await page.waitForFunction(() => document.activeElement?.getAttribute('maxlength') === '48');
    await dialog.getByRole('button', { name: 'Cancel', exact: true }).click();
    await dialog.waitFor({ state: 'hidden' });
  } finally { await page.close(); }
});

test('architecture view selection and resource review work by keyboard without applying infrastructure', async () => {
  const page = await openConsole();
  try {
    await page.getByRole('button', { name: 'Open project', exact: true }).first().click();
    await page.getByRole('button', { name: 'Architecture', exact: true }).click();
    const selector = page.getByRole('group', { name: 'Architecture view', exact: true });
    await selector.getByRole('button', { name: 'Canvas', exact: true }).focus();
    await page.keyboard.press('ArrowRight');
    assert.equal(await selector.getByRole('button', { name: 'List', exact: true }).getAttribute('aria-pressed'), 'true');
    await page.getByRole('button', { name: /API Gateway Gateway/ }).waitFor();
    await page.keyboard.press('Home');
    assert.equal(await selector.getByRole('button', { name: 'Canvas', exact: true }).getAttribute('aria-pressed'), 'true');
    await page.locator('.react-flow').waitFor();
    await page.getByRole('button', { name: 'Add resource', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: 'Add a resource', exact: true });
    await dialog.getByRole('button', { name: /Redis cache/ }).click();
    await dialog.waitFor({ state: 'hidden' });
    await page.getByRole('button', { name: /Review draft/ }).click();
    const review = page.getByRole('dialog', { name: 'Review draft', exact: true });
    await review.getByText('Redis Cache', { exact: true }).waitFor();
    await review.getByText('Changes remain a local draft in this demo. No infrastructure has been deployed.', { exact: true }).waitFor();
    await review.getByRole('button', { name: 'Mark reviewed', exact: true }).click();
    await review.waitFor({ state: 'hidden' });
    await page.getByText('Draft reviewed. No deployment was started.', { exact: true }).waitFor();
  } finally { await page.close(); }
});

test('new controls fit mobile and tablet layouts and use the console dark theme and Vietnamese labels', async () => {
  const page = await openConsole();
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  try {
    await page.getByRole('button', { name: 'EN', exact: true }).click();
    await page.getByRole('button', { name: 'Toggle theme', exact: true }).click();
    for (const width of [850, 390, 320]) {
      await page.setViewportSize({ width, height: 844 });
      await page.getByRole('button', { name: 'Tìm nhanh', exact: true }).click();
      const dialog = page.getByRole('dialog', { name: 'Tìm nhanh', exact: true });
      const search = dialog.getByRole('combobox', { name: 'Tìm dự án, trang và thao tác', exact: true });
      await search.fill('zzzz-nothing-matches');
      await dialog.getByText('Không có kết quả cho “zzzz-nothing-matches”', { exact: true }).waitFor();
      const box = await dialog.boundingBox();
      assert.ok(box.x >= 0 && box.x + box.width <= width, `dialog fits ${width}px`);
      assert.equal(await dialog.evaluate(element => getComputedStyle(element).backgroundColor), 'rgb(24, 24, 24)');
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
      assert.ok(await page.locator('.ops-topbar').evaluate(element => element.scrollWidth <= element.clientWidth), `header fits ${width}px`);
      if (width === 390) {
        await search.fill('');
        await dialog.getByRole('option', { name: /Storefront Platform/ }).waitFor();
        await mkdir('../.iac-agent/uiarc', { recursive: true });
        await page.screenshot({ path: '../.iac-agent/uiarc/mobile-search-dark-vi.png' });
      }
      await search.press('Escape');
      await dialog.waitFor({ state: 'hidden' });
    }
    await page.getByRole('button', { name: 'Open project', exact: true }).first().click();
    await page.keyboard.press('Control+k');
    const search = page.getByRole('combobox', { name: 'Tìm dự án, trang và thao tác', exact: true });
    await search.fill('Architecture');
    await search.press('Enter');
    const views = page.getByRole('group', { name: 'Chế độ xem kiến trúc', exact: true });
    await views.getByRole('button', { name: 'Sơ đồ', exact: true }).focus();
    await page.keyboard.press('End');
    assert.equal(await views.getByRole('button', { name: 'Danh sách', exact: true }).getAttribute('aria-pressed'), 'true');
    const toolbar = await page.locator('.architecture-toolbar').evaluate(element => ({ width: element.clientWidth, content: element.scrollWidth }));
    assert.ok(toolbar.content <= toolbar.width, `Vietnamese view controls fit 320px: ${JSON.stringify(toolbar)}`);
    await page.screenshot({ path: '../.iac-agent/uiarc/mobile-architecture-dark-vi.png' });
    assert.deepEqual(errors, []);
  } finally { await page.close(); }
});
