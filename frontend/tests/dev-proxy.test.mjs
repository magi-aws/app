import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtemp, rm } from 'node:fs/promises';
import { request } from 'node:http';
import { createServer as createNetServer } from 'node:net';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { after, before, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';

const backendDirectory = fileURLToPath(new URL('../../backend/', import.meta.url));
let backend;
let vite;
let directory;
let baseURL;

function post(origin, authority = new URL(baseURL).host, bearer) {
  // Use node:http so the explicit Host header is preserved for localhost aliases.
  return new Promise((resolve, reject) => {
    const req = request(`${baseURL}/api/v1/runs`, {
      method: 'POST', headers: { Host: authority, Origin: origin,
        'Content-Type': 'application/json', 'Content-Length': '2', ...(bearer ? { Authorization: 'Bearer ' + bearer } : {}) },
    }, (response) => {
      let body = '';
      response.setEncoding('utf8');
      response.on('data', (chunk) => { body += chunk; });
      response.on('end', () => {
        try { resolve({ status: response.statusCode, body: JSON.parse(body) }); }
        catch (error) { reject(error); }
      });
      response.on('error', reject);
    });
    req.on('error', reject);
    req.setTimeout(5000, () => req.destroy(new Error('Proxy request timed out')));
    req.end('{}');
  });
}

before(async () => {
  directory = await mkdtemp(join(tmpdir(), 'magi-proxy-'));
  const python = process.env.IAC_TEST_PYTHON || join(backendDirectory, '.venv/bin/python');
  backend = spawn(python, ['-B', '-m', 'iac_studio', '--api-only', '--port', '0', '--db', join(directory, 'test.sqlite')], {
    cwd: backendDirectory,
    env: { ...process.env, PYTHON_DOTENV_DISABLED: '1',
      IAC_ENVIRONMENT: 'local', IAC_MANAGED_POSTGRES: '0', IAC_MCP_TERRAFORM_URL: '', IAC_MCP_AWS_KNOWLEDGE_URL: '', IAC_MCP_AWS_API_URL: '', IAC_DEPLOYMENT_ENABLED: '0', IAC_CONVERSATION_DATABASE_URL: '',
      IAC_TRACE_PROVIDER: 'disabled', IAC_TRACING: '0', IAC_INTAKE_LLM_PROVIDER: 'fixture',
      IAC_ENGINE_MODE: 'embedded', IAC_LLM_PROVIDER: 'fixture', IAC_VALIDATION: 'catalog', IAC_WORKFLOW: 'python',
      IAC_AUTH_PROVIDER: 'disabled', IAC_ADMIN_API_TOKEN: '', IAC_MAINTENANCE_MODE: '0', IAC_ALLOWED_ORIGIN: '', IAC_API_TOKEN: 'proxy-test-token', IAC_COST_PROVIDER: 'disabled' },
  });
  const target = await new Promise((resolve, reject) => {
    let output = '';
    const timeout = setTimeout(() => reject(new Error(`Backend did not start: ${output}`)), 30_000);
    const read = (chunk) => {
      output += chunk;
      const match = output.match(/Uvicorn running on (http:\/\/127\.0\.0\.1:\d+)/);
      if (match) { clearTimeout(timeout); resolve(match[1]); }
    };
    backend.stdout.on('data', read);
    backend.stderr.on('data', read);
    backend.once('error', (error) => { clearTimeout(timeout); reject(error); });
    backend.once('exit', () => { clearTimeout(timeout); reject(new Error(`Backend stopped: ${output}`)); });
  });
  const previous = { IAC_BACKEND_URL: process.env.IAC_BACKEND_URL, IAC_API_TOKEN: process.env.IAC_API_TOKEN };
  try {
    process.env.IAC_BACKEND_URL = target;
    process.env.IAC_API_TOKEN = 'proxy-test-token';
    // Vite treats port 0 as its default port; reserve an available explicit port.
    const reservation = createNetServer();
    await new Promise((resolve) => reservation.listen(0, '127.0.0.1', resolve));
    const port = reservation.address().port;
    await new Promise((resolve, reject) => reservation.close((error) => error ? reject(error) : resolve()));
    vite = await createServer({ root: fileURLToPath(new URL('../', import.meta.url)), configFile: fileURLToPath(new URL('../vite.config.ts', import.meta.url)), server: { port }, optimizeDeps: { noDiscovery: true, include: [] }, logLevel: 'error' });
    await vite.listen();
    baseURL = `http://127.0.0.1:${vite.httpServer.address().port}`;
  } finally {
    for (const [key, value] of Object.entries(previous)) {
      if (value === undefined) delete process.env[key];
      else process.env[key] = value;
    }
  }
});

after(async () => {
  await vite?.close();
  if (backend && backend.exitCode === null && backend.signalCode === null) {
    const ended = new Promise((resolve) => backend.once('exit', resolve));
    backend.kill();
    const timeout = setTimeout(() => backend.kill('SIGKILL'), 5000);
    await ended;
    clearTimeout(timeout);
  }
  if (directory) await rm(directory, { recursive: true, force: true });
});

test('Vite forwards same-origin POSTs from both localhost and 127.0.0.1', async () => {
  for (const host of ['localhost', '127.0.0.1']) {
    const authority = `${host}:${new URL(baseURL).port}`;
    const response = await post(`http://${authority}`, authority);
    // The request must reach input validation, rather than fail origin or token policy.
    assert.equal(response.status, 400, `${host}: ${JSON.stringify(response.body)}`);
    assert.equal(response.body.error.code, 'INVALID_INPUT');
  }
});

test('Vite proxy continues to reject foreign origins', async () => {
  const response = await post('https://other.example');
  assert.equal(response.status, 403);
  assert.equal(response.body.error.code, 'ORIGIN_NOT_ALLOWED');
});

test('Vite preserves browser authorization instead of replacing a user session with its fallback token', async () => {
  const response = await post(baseURL, new URL(baseURL).host, 'browser-session');
  assert.equal(response.status, 401);
  assert.equal(response.body.error.code, 'UNAUTHORIZED');
});
