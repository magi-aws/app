import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

const source = path => readFile(new URL('../../' + path, import.meta.url), 'utf8');

test('containers serve the admin build and API separately', async () => {
  for (const file of ['frontend/Dockerfile', 'infra/docker/Dockerfile']) {
    assert.match(await source(file), /COPY .*\/dist-admin /);
  }
  for (const file of ['backend/Dockerfile', 'infra/docker/Dockerfile']) {
    assert.match(await source(file), /"--admin-port", "8002"/);
  }
  for (const name of ['default', 'production', 'fargate']) {
    const [workspace, admin] = (await source(`infra/nginx/${name}.conf`)).split('server_name ${ADMIN_HOST};');
    assert.match(workspace, /root \/usr\/share\/nginx\/html;/);
    assert.match(workspace, /:8000/);
    assert.match(admin, /root \/usr\/share\/nginx\/admin;/);
    assert.match(admin, /:8002/);
    assert.doesNotMatch(admin, /:8000/);
  }
  assert.ok((await source('compose.yaml')).includes('127.0.0.1:${ADMIN_PORT:-8089}:8081'));
  assert.ok((await source('infra/docker/compose.yaml')).includes('127.0.0.1:8089:8002'));
});
