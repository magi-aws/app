import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { pick, startBrowserFixture } from './support/browser-fixture.mjs';

test('Cognito PKCE, private S3 via HTTP engine, session restore, owner isolation and logout', async () => {
  const fixture = await startBrowserFixture({ mode: 'http', cognito: true });
  const { baseURL, browser, sessions: [alice, bob] } = fixture;
  const domain = 'https://magi-test.auth.us-east-1.amazoncognito.com';
  const headers = { 'Access-Control-Allow-Origin': baseURL, 'Access-Control-Allow-Headers': '*',
    'Access-Control-Allow-Credentials': 'true' };
  let challenge, redeemed = 0, refreshed = 0, loggedOut = false;
  try {
    const page = await browser.newPage({ locale: 'en-US' });
    await page.route(domain + '/**', async route => {
      const url = new URL(route.request().url());
      if (route.request().method() === 'OPTIONS') return route.fulfill({ status: 204, headers });
      if (url.pathname === '/signup') {
        for (const key of ['client_id', 'redirect_uri', 'code_challenge', 'state']) assert.ok(url.searchParams.get(key), key);
        return route.fulfill({ contentType: 'text/html', body: 'signup' });
      }
      if (url.pathname === '/oauth2/authorize') {
        assert.equal(url.searchParams.get('client_id'), 'testclient');
        assert.equal(url.searchParams.get('response_type'), 'code');
        assert.equal(url.searchParams.get('code_challenge_method'), 'S256');
        assert.equal(url.searchParams.get('redirect_uri'), baseURL + '/');
        assert.ok(url.searchParams.get('scope').split(' ').includes('magi/api'));
        challenge = url.searchParams.get('code_challenge');
        const callback = new URL(baseURL);
        callback.searchParams.set('code', 'one-use-code');
        callback.searchParams.set('state', url.searchParams.get('state'));
        return route.fulfill({ status: 302, headers: { Location: callback.href } });
      }
      if (url.pathname === '/oauth2/token') {
        const body = new URLSearchParams(route.request().postData());
        if (body.get('grant_type') === 'refresh_token') {
          assert.equal(body.get('refresh_token'), alice.refresh_token);
          refreshed++;
          return route.fulfill({ headers, json: alice });
        }
        assert.equal(body.get('code'), 'one-use-code');
        assert.equal(createHash('sha256').update(body.get('code_verifier')).digest('base64url'), challenge);
        redeemed++;
        return route.fulfill({ headers, json: alice });
      }
      if (url.pathname === '/oauth2/revoke') return route.fulfill({ status: 200, headers, body: '' });
      assert.equal(url.pathname, '/logout');
      assert.equal(url.searchParams.get('logout_uri'), baseURL + '/');
      loggedOut = true;
      return route.fulfill({ status: 302, headers: { Location: baseURL + '/' } });
    });
    const calls = [];
    page.on('request', request => { if (request.url().includes('/api/')) calls.push(new URL(request.url()).pathname); });
    await page.goto(baseURL);
    for (const width of [360, 560]) {
      await page.setViewportSize({ width, height: 800 });
      await pick(page.getByRole('combobox', { name: 'Interface language' }), 'vi');
      await pick(page.getByRole('combobox', { name: 'Giao diện', exact: true }), 'dark');
      await page.locator('html[data-theme=dark]').waitFor();
      assert.equal(await page.locator('.landing').evaluate(el => el.scrollWidth), width);
      await pick(page.getByRole('combobox', { name: 'Ngôn ngữ giao diện' }), 'en');
      await pick(page.getByRole('combobox', { name: 'Appearance' }), 'system');
      assert.equal(await page.locator('.landing').evaluate(el => el.scrollWidth), width);
    }
    await page.setViewportSize({ width: 1280, height: 720 });
    for (const [name, services, zone] of [['LLMOps pipeline', 'SageMaker', 'us-east-1'], ['Online shop in 3 Availability Zones', 'RDS', 'ap-southeast-1c']]) {
      await page.getByRole('button', { name }).click();
      const diagram = page.getByRole('group', { name: new RegExp('Architecture diagram.*' + services) });
      await diagram.getByText(zone).waitFor();
      assert.ok((await diagram.boundingBox()).width > 1200, 'The architecture runs edge to edge');
    }
    assert.equal(await page.getByRole('link', { name: /Download/ }).count(), 0);
    await page.getByRole('button', { name: 'New Orders', exact: true }).click();
    const code = page.getByRole('region', { name: 'Code of New Orders' });
    await code.getByText('resource "aws_sqs_queue" "mail"').waitFor();
    await code.getByRole('button', { name: 'CloudFormation' }).click();
    await code.getByText('AWS::SQS::Queue').waitFor();
    await page.keyboard.press('Escape');
    await code.waitFor({ state: 'hidden' });
    assert.equal(await page.locator('.part:focus').getAttribute('data-part'), 'New Orders');
    await page.keyboard.press('Enter');
    await code.waitFor();
    await code.getByRole('button', { name: 'Close' }).click();
    assert.deepEqual([...new Set(calls)], ['/api/v1/auth/config']);
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await page.locator('.survey .delegate').click();
    await page.getByRole('textbox', { name: 'Write a message' }).fill('Tạo S3 private ở Tokyo, bật versioning.');
    assert.equal(new URL(page.url()).searchParams.has('code'), false);
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await page.getByRole('button', { name: /^(Create the code|Tạo code)$/ }).click();
    await page.locator('[popovertarget=downloads]').click();
    await page.getByRole('link', { name: 'Download Terraform ZIP' }).waitFor();
    await page.evaluate(() => {
      const key = Object.keys(sessionStorage).find(name => name.startsWith('oidc.user:'));
      const stored = JSON.parse(sessionStorage.getItem(key));
      sessionStorage.setItem(key, JSON.stringify({ ...stored, expires_at: Math.floor(Date.now() / 1000) - 5 }));
    });
    await page.reload();
    await page.locator('[popovertarget=downloads]').click();
    await page.getByRole('link', { name: 'Download Terraform ZIP' }).waitFor();
    assert.equal(redeemed, 1);
    assert.equal(refreshed, 1);
    const request = (path, token) => fetch(baseURL + '/api/v1/' + path, { headers: { Authorization: 'Bearer ' + token } });
    const id = await page.evaluate(() => JSON.parse(localStorage.getItem(
      Object.keys(localStorage).find(key => key.startsWith('iac-studio.runs.')))).active);
    const conversation = await (await request('conversations/' + id, alice.access_token)).json();
    const zip = 'runs/' + conversation.run.run_id + '/artifacts/terraform.zip';
    assert.equal((await request(zip, alice.access_token)).status, 200);
    const evidence = await (await request(zip.replace('terraform.zip', 'knowledge.json'), alice.access_token)).json();
    assert.deepEqual(evidence.tool_calls, [{ name: 'search_aws_documentation', status: 'ok' }]);
    assert.equal((await request(zip, bob.access_token)).status, 404);
    assert.equal((await request('conversations/' + id, bob.access_token)).status, 404);
    assert.equal((await request('conversations/' + id, alice.id_token)).status, 401);
    assert.equal((await request('operations', alice.access_token)).status, 404);
    await page.getByRole('button', { name: 'Account', exact: true }).first().click();
    const account = page.getByRole('main', { name: 'Your account' });
    await account.getByRole('button', { name: 'Change password' }).waitFor();
    assert.equal(new URL(page.url()).pathname, '/account');
    await page.goBack();
    await account.waitFor({ state: 'hidden' });
    assert.equal(new URL(page.url()).pathname.startsWith('/c/' + id), true);
    await page.goForward();
    await account.waitFor();
    if (process.env.MAGI_SHOTS) for (const [name, language, theme, width] of [['light', 'vi', 'light', 1440], ['dark', 'vi', 'dark', 1440], ['phone', 'vi', 'light', 390], ['en', 'en', 'light', 1280]]) {
      await page.evaluate(([l, t]) => { localStorage.setItem('magi.language', l); localStorage.setItem('magi.theme', t); }, [language, theme]);
      await page.setViewportSize({ width, height: 900 });
      await page.reload();
      await page.locator('.account-page').waitFor();
      await page.screenshot({ path: process.env.MAGI_SHOTS + '/account-' + name + '.png' });
    }
    await page.getByRole('link', { name: 'Home page' }).click();
    await page.getByRole('group', { name: /Architecture diagram/ }).waitFor();
    assert.equal(new URL(page.url()).pathname, '/home');
    await page.getByRole('button', { name: 'Open my chats' }).click();
    await page.getByRole('button', { name: 'Account', exact: true }).click();
    await account.waitFor();
    await account.getByRole('button', { name: 'Delete all chats' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Delete all chats' }).click();
    await account.getByText('All your chats were deleted.').waitFor();
    assert.equal((await request('conversations/' + id, alice.access_token)).status, 404);
    await account.getByRole('button', { name: 'Sign out', exact: true }).click();
    await page.getByRole('button', { name: 'Sign in', exact: true }).waitFor();
    assert.equal(loggedOut, true);
    if (process.env.MAGI_SHOTS) await page.screenshot({ path: process.env.MAGI_SHOTS + '/signin.png' });
    await page.getByRole('button', { name: 'Create account' }).click();
    await page.waitForFunction(() => document.body.textContent === 'signup');
    assert.equal(redeemed, 1);
    await page.goto(baseURL + '/?code=untrusted&state=wrong');
    await page.getByRole('alert').waitFor();
    assert.equal(redeemed, 1);
    assert.equal(new URL(page.url()).search, '');
  } finally { await fixture.close(); }
});
