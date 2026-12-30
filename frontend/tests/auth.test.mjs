import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { pick, startBrowserFixture } from './support/browser-fixture.mjs';
let fixture;
before(async () => { fixture = await startBrowserFixture(); });
after(async () => { await fixture?.close(); });
const user = { id: '11111111-1111-4111-8111-111111111111', email: 'member@example.test', aud: 'authenticated', app_metadata: {}, user_metadata: {}, created_at: '2026-01-01T00:00:00Z' };
const token = ['eyJhbGciOiJIUzI1NiJ9', Buffer.from(JSON.stringify({ sub: user.id, role: 'authenticated', exp: Math.floor(Date.now() / 1000) + 3600 })).toString('base64url'), 'test-signature'].join('.');
const session = { access_token: token, refresh_token: 'test-refresh', expires_in: 3600, token_type: 'bearer', user };
async function mockAuth(page, handler) {
  await page.route('**/api/v1/auth/config', (route) => route.fulfill({ json: { provider: 'supabase', url: 'https://project.supabase.test', publishable_key: 'sb_publishable_test' } }));
  await page.route('https://project.supabase.test/**', async (route) => {
    if (route.request().method() === 'OPTIONS') return route.fulfill({ status: 204, headers: { 'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': '*' } });
    const reply = await handler(route.request());
    await route.fulfill({ headers: { 'Access-Control-Allow-Origin': '*', 'X-Supabase-Api-Version': '2024-01-01', 'Access-Control-Expose-Headers': 'X-Supabase-Api-Version' }, ...reply });
  });
}

for (const [status, heading] of [
  [502, 'Sign-in service temporarily unavailable'],
  [504, 'The request took too long'],
]) test(`auth configuration HTTP ${status} has a safe recovery page`, async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 390, height: 844 } });
  try {
    await page.clock.install();
    let failed = true;
    await page.route('**/api/v1/auth/config', route => failed
      ? route.fulfill({ status, headers: { 'Retry-After': '1' }, json: { error: { code: 'UPSTREAM_FAILURE', message: 'private-provider-details' } } })
      : route.fulfill({ json: { provider: 'disabled' } }));
    await page.goto(fixture.baseURL);
    await page.getByRole('heading', { name: heading, exact: true }).waitFor();
    assert.equal(await page.getByText('private-provider-details').count(), 0);
    failed = false;
    await page.getByRole('button', { name: 'Try again', exact: true }).click();
    await page.locator('.survey .delegate').click();
    await page.getByRole('textbox', { name: 'Write a message' }).waitFor();
  } finally { await page.close(); }
});

test('auth configuration network failure has a recovery page and retries cleanly', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 390, height: 844 } });
  try {
    await page.clock.install();
    let failed = true;
    await page.route('**/api/v1/auth/config', route => failed ? route.abort('failed')
      : route.fulfill({ json: { provider: 'disabled' } }));
    await page.goto(fixture.baseURL);
    await page.getByRole('heading', { name: 'Sign-in service temporarily unavailable', exact: true }).waitFor();
    failed = false;
    await page.getByRole('button', { name: 'Try again', exact: true }).click();
    await page.locator('.survey .delegate').click();
    await page.getByRole('textbox', { name: 'Write a message' }).waitFor();
  } finally { await page.close(); }
});

test('registration, validation, forgot password, login, session headers and logout use the Supabase module', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 390, height: 844 } });
  try {
    const calls = [];
    let invalid = true;
    await mockAuth(page, async (request) => {
      calls.push({ url: request.url(), body: request.postDataJSON() });
      if (request.url().includes('/signup')) return { json: { user, session: null } };
      if (request.url().includes('/token')) return invalid ? { status: 400, json: { code: 'invalid_credentials', msg: 'private provider message' } } : { json: session };
      if (request.url().includes('/logout')) return { status: 204, body: '' };
      return { json: {} };
    });
    await page.goto(fixture.baseURL);
    await page.getByRole('button', { name: 'Create account', exact: true }).click();
    await page.getByRole('textbox', { name: 'Email', exact: true }).fill(user.email);
    await page.getByLabel('Password', { exact: true }).fill('example-password');
    await page.getByLabel('Confirm password', { exact: true }).fill('mismatch');
    await page.getByRole('button', { name: 'Create account', exact: true }).click();
    await page.getByRole('alert').getByText('Passwords do not match.').waitFor();
    assert.equal(calls.length, 0);
    await page.getByLabel('Confirm password', { exact: true }).fill('example-password');
    await page.getByRole('button', { name: 'Create account', exact: true }).click();
    await page.getByText('Check your email to confirm your account, then sign in.').waitFor();
    assert.ok(calls[0].url.includes('/signup'));
    await page.getByRole('button', { name: 'Back to sign in', exact: true }).click();
    await page.getByRole('button', { name: 'Forgot password?', exact: true }).click();
    await page.getByRole('button', { name: 'Send reset link', exact: true }).click();
    await page.getByText('If an account exists for this email, you will receive a password reset link.').waitFor();
    const recovery = calls.find((value) => value.url.includes('/recover'));
    assert.ok(recovery.body.code_challenge);
    assert.equal(recovery.body.email, user.email);
    await page.getByRole('button', { name: 'Back to sign in', exact: true }).click();
    await page.getByLabel('Password', { exact: true }).fill('wrong-password');
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await page.getByRole('alert').getByText('The email or password is incorrect.').waitFor();
    assert.equal(await page.getByText('private provider message').count(), 0);
    invalid = false;
    const authorized = page.waitForRequest((request) => request.url().endsWith('/api/v1/ready') && request.headers().authorization === 'Bearer ' + token);
    await page.getByLabel('Password', { exact: true }).fill('example-password');
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await authorized;
    await page.locator('.survey .delegate').click();
    await page.getByRole('textbox', { name: 'Write a message' }).waitFor();
    assert.equal(await page.locator('.sidebar-account .sidebar-nav-label').textContent(), user.email);
    await page.locator('[popovertarget=settings]').click();
    await page.getByRole('button', { name: 'Account', exact: true }).filter({ visible: true }).click();
    await page.getByRole('button', { name: 'Sign out', exact: true }).click();
    await page.getByRole('heading', { name: 'Sign in to your account' }).waitFor();
    assert.equal(await page.locator('.layout').count(), 0);
    assert.ok(calls.some((value) => value.url.includes('/logout')));
  } finally { await page.close(); }
});

test('the SDK restores an expired session, rotates its refresh token and sends only the new access token to the backend', async () => {
  const page = await fixture.browser.newPage();
  try {
    const expired = { ...session, expires_at: Math.floor(Date.now()/1000)-120 };
    const newToken = token.slice(0, -'test-signature'.length) + 'rotated-signature';
    const rotated = { ...session, access_token: newToken, refresh_token: 'rotated-refresh', expires_at: Math.floor(Date.now()/1000)+3600 };
    let refreshes = 0;
    await page.addInitScript(value => {
      if (!localStorage.getItem('sb-project-auth-token')) localStorage.setItem('sb-project-auth-token', JSON.stringify(value));
    }, expired);
    await mockAuth(page, async request => {
      if (request.url().includes('grant_type=refresh_token')) {
        refreshes++;
        assert.equal(request.postDataJSON().refresh_token, 'test-refresh');
        return { json: rotated };
      }
      return { json: user };
    });
    const authorized = page.waitForRequest(request => request.url().endsWith('/api/v1/ready') && request.headers().authorization === 'Bearer '+newToken);
    await page.goto(fixture.baseURL);
    await authorized;
    await page.locator('.survey .delegate').click();
    await page.getByRole('textbox', { name: 'Write a message' }).waitFor();
    assert.equal(refreshes, 1);
    const stored = await page.evaluate(() => JSON.parse(localStorage.getItem('sb-project-auth-token')));
    assert.equal(stored.refresh_token, rotated.refresh_token);
    assert.equal(stored.access_token, newToken);
    await page.reload();
    await page.locator('.survey .delegate').click();
    await page.getByRole('textbox', { name: 'Write a message' }).waitFor();
    assert.equal(refreshes, 1);
  } finally { await page.close(); }
});

test('a rejected refresh token clears the persisted session and returns to sign in', async () => {
  const page = await fixture.browser.newPage();
  try {
    await page.addInitScript(value => localStorage.setItem('sb-project-auth-token', JSON.stringify(value)),
      { ...session, expires_at: Math.floor(Date.now()/1000)-120 });
    let refreshes = 0;
    const protectedCalls = [];
    page.on('request', request => { if (request.url().includes('/api/v1/') && !request.url().endsWith('/auth/config')) protectedCalls.push(request.url()); });
    await mockAuth(page, async request => {
      assert.ok(request.url().includes('grant_type=refresh_token'));
      refreshes++;
      return { status: 400, json: { code: 'refresh_token_not_found', msg: 'Refresh token is invalid' } };
    });
    await page.goto(fixture.baseURL);
    await page.getByRole('heading', { name: 'Sign in to your account' }).waitFor();
    assert.equal(refreshes, 1);
    assert.equal(await page.evaluate(() => localStorage.getItem('sb-project-auth-token')), null);
    assert.deepEqual(protectedCalls, []);
  } finally { await page.close(); }
});

test('real SDK password recovery exchanges a PKCE code before updating the password', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 320, height: 700 } });
  try {
    let redirect, updated;
    await mockAuth(page, async (request) => {
      if (request.url().includes('/recover')) { redirect = new URL(request.url()).searchParams.get('redirect_to'); return { json: {} }; }
      if (request.url().includes('grant_type=pkce')) return { json: session };
      if (request.method() === 'PUT' && request.url().includes('/user')) { updated = request.postDataJSON(); return { json: user }; }
      return { json: user };
    });
    await page.goto(fixture.baseURL);
    await page.getByRole('button', { name: 'Forgot password?', exact: true }).click();
    await page.getByRole('textbox', { name: 'Email', exact: true }).fill(user.email);
    await page.getByRole('button', { name: 'Send reset link', exact: true }).click();
    await page.getByText('If an account exists for this email, you will receive a password reset link.').waitFor();
    const callback = new URL(redirect); callback.searchParams.set('code', 'recovery-code');
    await page.goto(callback.href);
    await page.getByRole('heading', { name: 'Choose a new password' }).waitFor();
    await page.getByLabel('New password', { exact: true }).fill('new-example-password');
    await page.getByLabel('Confirm password', { exact: true }).fill('new-example-password');
    await page.getByRole('button', { name: 'Save new password', exact: true }).click();
    await page.locator('.survey .delegate').click();
    await page.getByRole('textbox', { name: 'Write a message' }).waitFor();
    assert.equal(updated.password, 'new-example-password');
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 320);
  } finally { await page.close(); }
});

test('an expired backend session returns to login without replaying the failed action', async () => {
  const page = await fixture.browser.newPage();
  try {
    await mockAuth(page, async (request) => request.url().includes('/token') ? { json: session } : { status: 204, body: '' });
    await page.goto(fixture.baseURL);
    await page.getByRole('textbox', { name: 'Email', exact: true }).fill(user.email);
    await page.getByLabel('Password', { exact: true }).fill('example-password');
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await page.locator('.survey .delegate').click();
    const input = page.getByRole('textbox', { name: 'Write a message' });
    await input.fill('What is S3?');
    let attempts = 0;
    await page.route('**/api/v1/conversations', (route) => {
      if (route.request().method() !== 'POST') return route.continue();
      attempts++; return route.fulfill({ status: 401, json: { error: { code: 'UNAUTHORIZED' } } });
    });
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await page.getByRole('heading', { name: 'Sign in to your account' }).waitFor();
    await page.getByText('Your session expired. Sign in again to continue.').waitFor();
    assert.equal(attempts, 1);
  } finally { await page.close(); }
});

test('source and ZIP downloads carry the session token through the authenticated API', { timeout: 60_000 }, async () => {
  const page = await fixture.browser.newPage({ acceptDownloads: true, viewport: { width: 1440, height: 1000 } });
  try {
    await mockAuth(page, async (request) => request.url().includes('/token') ? { json: session } : { json: user });
    await page.goto(fixture.baseURL);
    await page.getByRole('textbox', { name: 'Email', exact: true }).fill(user.email);
    await page.getByLabel('Password', { exact: true }).fill('example-password');
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await page.locator('.survey .delegate').click();
    await page.getByRole('textbox', { name: 'Write a message' }).fill('Create a private S3 bucket with versioning in Tokyo.');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await page.getByRole('button', { name: /^(Create the code|Tạo code)$/ }).click();
    const zip = page.getByRole('link', { name: 'Download Terraform ZIP' });
    await page.locator('[popovertarget=downloads]').click();
    await zip.waitFor();
    for (const [label, filename] of [['Download Terraform ZIP', 'terraform.zip'], ['Download source', 'main.tf']]) {
      if (filename === 'main.tf') await page.getByRole('navigation', { name: 'Workspace views' }).getByRole('button', { name: 'Source code', exact: true }).click();
      if (filename === 'main.tf') await page.locator('[popovertarget=downloads]').click();
      const authenticated = page.waitForRequest((request) => request.url().endsWith('/artifacts/' + filename) && request.headers().authorization === 'Bearer ' + token);
      const downloaded = page.waitForEvent('download');
      await page.getByRole('link', { name: label, exact: true }).click();
      await authenticated;
      assert.equal((await downloaded).suggestedFilename(), filename);
    }
  } finally { await page.close(); }
});

test('expired email links explain the next step without exposing provider error details', async () => {
  const page = await fixture.browser.newPage();
  try {
    await mockAuth(page, async () => ({ json: {} }));
    await page.goto(fixture.baseURL + '/?error=access_denied&error_code=otp_expired&error_description=private-provider-details');
    await page.getByRole('heading', { name: 'Sign in to your account' }).waitFor();
    await page.getByRole('alert').getByText('This sign-in link is invalid or expired. Request a new reset link or sign in.').waitFor();
    assert.equal(await page.getByText('private-provider-details').count(), 0);
    assert.equal(new URL(page.url()).search, '');
    await page.getByRole('button', { name: 'Forgot password?', exact: true }).click();
    await page.getByRole('heading', { name: 'Reset your password' }).waitFor();
  } finally { await page.close(); }
});

test('Vietnamese account controls and validation fit phone and short viewports', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 320, height: 700 } });
  try {
    await mockAuth(page, async () => ({ json: {} }));
    await page.goto(fixture.baseURL);
    await pick(page.getByRole('combobox', { name: 'Interface language' }), 'vi');
    await page.getByRole('button', { name: 'Tạo tài khoản', exact: true }).click();
    await page.getByRole('heading', { name: 'Tạo tài khoản của bạn' }).waitFor();
    await page.getByRole('textbox', { name: 'Email', exact: true }).fill(user.email);
    await page.getByLabel('Mật khẩu', { exact: true }).fill('example-password');
    await page.getByLabel('Xác nhận mật khẩu', { exact: true }).fill('mismatch');
    await page.getByRole('checkbox', { name: 'Hiện mật khẩu' }).check();
    assert.equal(await page.getByLabel('Mật khẩu', { exact: true }).getAttribute('type'), 'text');
    await page.getByRole('button', { name: 'Tạo tài khoản', exact: true }).click();
    await page.getByRole('alert').getByText('Mật khẩu xác nhận không khớp.').waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 320);
    await page.setViewportSize({ width: 844, height: 390 });
    await page.getByRole('button', { name: 'Quay lại đăng nhập', exact: true }).click();
    await page.getByRole('heading', { name: 'Đăng nhập' }).waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 844);
  } finally { await page.close(); }
});

test('field validation explains and focuses the invalid control before contacting Supabase', async () => {
  const page = await fixture.browser.newPage();
  try {
    let attempts = 0;
    await mockAuth(page, async () => { attempts++; return { json: {} }; });
    await page.goto(fixture.baseURL);
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    const email = page.getByRole('textbox', { name: 'Email', exact: true });
    await page.getByText('Enter your email address.', { exact: true }).waitFor();
    assert.equal(await email.getAttribute('aria-invalid'), 'true');
    assert.equal(await email.evaluate((element) => element === document.activeElement), true);
    assert.equal(await email.getAttribute('aria-describedby'), 'auth-email-error');
    await email.fill('missing-at-sign');
    await page.getByLabel('Password', { exact: true }).fill('test-password');
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await page.getByText('Enter a valid email address.', { exact: true }).waitFor();
    await page.getByRole('button', { name: 'Create account', exact: true }).click();
    await email.fill(user.email);
    await page.getByLabel('Password', { exact: true }).fill('short');
    await page.getByLabel('Confirm password', { exact: true }).fill('different');
    await page.getByRole('button', { name: 'Create account', exact: true }).click();
    const password = page.getByLabel('Password', { exact: true });
    assert.equal(await password.evaluate((element) => element === document.activeElement), true);
    await page.getByText('Use at least 8 characters.', { exact: true }).waitFor();
    assert.equal(attempts, 0);
    await password.fill('example-password');
    assert.equal(await password.getAttribute('aria-invalid'), 'false');
  } finally { await page.close(); }
});
