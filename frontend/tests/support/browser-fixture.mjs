import { spawn } from 'node:child_process';
import { access, mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

/** Real Studio + Chromium with isolated data and offline providers unless AWS public docs are explicitly requested. */
export async function startBrowserFixture({ mode = process.env.IAC_TEST_ENGINE_MODE || 'embedded', validation = 'catalog', awsDocs = false, cognito = false, demo = false, postgres = false } = {}) {
  const backend = fileURLToPath(new URL('../../../backend/', import.meta.url));
  const python = process.env.IAC_TEST_PYTHON || join(backend, '.venv', 'bin', 'python');
  await access(python);
  const directory = await mkdtemp(join(tmpdir(), 'magi-aws-browser-'));
  let server, engineServer, browser;
  async function close() {
    await browser?.close();
    for (const process of [server, engineServer]) if (process && process.exitCode === null && process.signalCode === null) {
      const ended = new Promise((resolve) => process.once('exit', resolve));
      process.kill();
      const force = setTimeout(() => process.kill('SIGKILL'), 5000);
      await ended;
      clearTimeout(force);
    }
    await rm(directory, { force: true, recursive: true });
  }
  function ready(process, servers = 1) {
    return new Promise((resolve, reject) => {
      let output = '';
      const timeout = setTimeout(() => reject(new Error(`Backend did not start:\n${output}`)), 30_000);
      const listen = (chunk) => {
        output += chunk;
        // The workspace starts first; the admin app, when requested, is second.
        const urls = [...output.matchAll(/Uvicorn running on (http:\/\/127\.0\.0\.1:\d+)/g)].map((match) => match[1]);
        if (urls.length >= servers) { clearTimeout(timeout); resolve(servers === 1 ? urls[0] : urls); }
      };
      process.stdout.on('data', listen);
      process.stderr.on('data', listen);
      process.once('error', (error) => { clearTimeout(timeout); reject(error); });
      process.once('exit', () => { clearTimeout(timeout); reject(new Error(`Backend stopped:\n${output}`)); });
    });
  }
  try {
    if (!['http', 'embedded'].includes(mode)) throw new Error('IAC_TEST_ENGINE_MODE must be http or embedded');
    if (!['catalog', 'terraform'].includes(validation)) throw new Error('Invalid validation profile');
    const env = { ...process.env, PYTHON_DOTENV_DISABLED: '1',
      IAC_ENVIRONMENT: 'local', IAC_MANAGED_POSTGRES: '0', IAC_CLOUDWATCH_EMF: '0',
      IAC_COGNITO_HTTPS_PROXY: '', IAC_MCP_TERRAFORM_URL: '', IAC_MCP_AWS_API_URL: '',
      IAC_MCP_AWS_KNOWLEDGE_URL: awsDocs ? 'https://knowledge-mcp.global.api.aws' : '',
      IAC_LLM_PROVIDER: 'fixture', IAC_INTAKE_LLM_PROVIDER: 'fixture', IAC_LLM_CALL_MODE: 'full',
      IAC_DEPLOYMENT_ENABLED: '0', IAC_CONVERSATION_DATABASE_URL: '', IAC_TRACE_PROVIDER: 'disabled', IAC_TRACING: '0',
      IAC_VALIDATION: validation, IAC_WORKFLOW: 'python',
      IAC_ALLOWED_ORIGIN: '', IAC_COST_PROVIDER: 'disabled', IAC_LANGFUSE: '0', IAC_MAINTENANCE_MODE: '0',
      IAC_ADMIN_API_TOKEN: '', IAC_AUTH_PROVIDER: 'disabled', IAC_VERSION_DIRECTORY: join(directory, 'code-versions') };
    const { TEST_IAC_CONVERSATION_DATABASE_URL: appDb, TEST_IAC_ENGINE_DATABASE_URL: engineDb } = env;
    if (postgres && (!appDb || !engineDb || mode !== 'http')) throw new Error('Missing PostgreSQL flow settings');
    for (const key of ['TEST_IAC_CONVERSATION_DATABASE_URL', 'TEST_IAC_ENGINE_DATABASE_URL',
      'IAC_TEST_POSTGRES_URL', 'IAC_TEST_RESTORE_URL', 'IAC_ENGINE_DATABASE_URL']) delete env[key];
    let engineURL = '';
    if (mode === 'http') {
      const engineArgs = cognito ? [fileURLToPath(new URL('./sagemaker_engine.py', import.meta.url))] : ['-m', 'iac_agent'];
      engineServer = spawn(python, ['-B', ...engineArgs, '--port', '0', '--db', join(directory, 'engine.sqlite')], {
        cwd: backend, env: { ...env, IAC_ENGINE_DATABASE_URL: postgres ? engineDb : '', IAC_API_TOKEN: 'browser-fixture-engine-token' },
      });
      engineURL = await ready(engineServer);
    }
    const args = cognito ? ['-B', fileURLToPath(new URL('./cognito_server.py', import.meta.url)), directory]
      : ['-B', '-m', 'iac_studio', '--port', '0', '--admin-port', '0', '--db', join(directory, 'app.sqlite')];
    if (demo) {
      // Keep sample data out of dist, including when browser suites run concurrently.
      const { build } = await import('vite');
      const outDir = join(directory, 'demo');
      await build({ mode: 'demo', logLevel: 'error', build: { outDir } });
      args.push('--frontend', outDir);
    }
    server = spawn(python, args, {
      cwd: backend, env: { ...env, IAC_CONVERSATION_DATABASE_URL: postgres ? appDb : '', IAC_INITIALIZE_SCHEMA: '0',
        IAC_ENGINE_MODE: mode, IAC_ENGINE_URL: engineURL,
        IAC_ENGINE_TOKEN: 'browser-fixture-engine-token', IAC_API_TOKEN: '' },
    });
    const [baseURL, adminURL] = cognito ? [await ready(server)] : await ready(server, 2);
    browser = await chromium.launch();
    const sessions = cognito ? JSON.parse(await readFile(join(directory, 'test-sessions.json'), 'utf8')) : null;
    return { browser, baseURL, adminURL, close, python, sessions };
  } catch (error) { await close(); throw error; }
}

export async function pick(control, value) {
  const page = control.page();
  await control.click();
  const options = page.getByRole('listbox').getByRole('option');
  await (typeof value === 'number' ? options.nth(value) : options.and(page.locator('[data-value="' + value + '"]'))).click();
}

export async function pickPreference(control, value) {
  const page = control.page();
  await openSettings(page);
  await control.locator('button[value="' + value + '"]').click();
  await page.locator('.account-back').click();
}

/** Preferences live on the account page, reached from the bottom of the sidebar. */
export async function openSettings(page) {
  const button = page.locator('.sidebar-account').last();
  // After a reload neither exists yet, so wait before deciding which one this screen has.
  await page.locator('.menu-toggle, .sidebar-account').filter({ visible: true }).first().waitFor();
  const menu = page.locator('.menu-toggle').filter({ visible: true }).first();
  if (await menu.count()) await menu.click();
  await button.click();
  await page.locator('.account-page').waitFor();
}
