import { spawn } from 'node:child_process';
import { access, mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

/** Real Studio + Chromium with isolated data and explicitly offline providers. */
export async function startBrowserFixture() {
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
  function ready(process) {
    return new Promise((resolve, reject) => {
      let output = '';
      const timeout = setTimeout(() => reject(new Error(`Backend did not start:\n${output}`)), 10_000);
      const listen = (chunk) => {
        output += chunk;
        const match = output.match(/Uvicorn running on (http:\/\/127\.0\.0\.1:\d+)/);
        if (match) { clearTimeout(timeout); resolve(match[1]); }
      };
      process.stdout.on('data', listen);
      process.stderr.on('data', listen);
      process.once('error', (error) => { clearTimeout(timeout); reject(error); });
      process.once('exit', () => { clearTimeout(timeout); reject(new Error(`Backend stopped:\n${output}`)); });
    });
  }
  try {
    const mode = process.env.IAC_TEST_ENGINE_MODE || 'embedded';
    if (!['http', 'embedded'].includes(mode)) throw new Error('IAC_TEST_ENGINE_MODE must be http or embedded');
    const env = { ...process.env, IAC_LLM_PROVIDER: 'fixture', IAC_VALIDATION: 'catalog', IAC_WORKFLOW: 'python',
      IAC_ALLOWED_ORIGIN: '', IAC_COST_PROVIDER: 'disabled', IAC_LANGFUSE: '0', IAC_MAINTENANCE_MODE: '0',
      IAC_ADMIN_API_TOKEN: '', IAC_AUTH_PROVIDER: 'disabled', IAC_VERSION_DIRECTORY: join(directory, 'code-versions') };
    let engineURL = '';
    if (mode === 'http') {
      engineServer = spawn(python, ['-B', '-m', 'iac_agent', '--port', '0', '--db', join(directory, 'engine.sqlite')], {
        cwd: backend, env: { ...env, IAC_API_TOKEN: 'browser-fixture-engine-token' },
      });
      engineURL = await ready(engineServer);
    }
    server = spawn(python, ['-B', '-m', 'iac_studio', '--port', '0', '--db', join(directory, 'app.sqlite')], {
      cwd: backend, env: { ...env, IAC_ENGINE_MODE: mode, IAC_ENGINE_URL: engineURL,
        IAC_ENGINE_TOKEN: 'browser-fixture-engine-token', IAC_API_TOKEN: '' },
    });
    const baseURL = await ready(server);
    browser = await chromium.launch();
    return { browser, baseURL, close };
  } catch (error) { await close(); throw error; }
}
