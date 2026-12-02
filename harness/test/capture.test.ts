import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { once } from 'node:events';
import { readFile, rm, stat } from 'node:fs/promises';
import { createServer } from 'node:http';
import type { AddressInfo } from 'node:net';
import { dirname } from 'node:path';
import { test } from 'node:test';
import { promisify } from 'node:util';

test('capture creates a private review draft from one read-only session lookup', async t => {
  const requests: string[] = [];
  const server = createServer((req, res) => {
    requests.push(`${req.method} ${req.url}`);
    res.end(JSON.stringify({ prompt: 'M6 bracket for person@example.org; /home/alice/plan', model: 'demo/model',
      running: false, transcript: [
        { role: 'tool', text: 'private tool output' },
        { role: 'user', text: '用户回答：\nMaterial -> steel\nAccount -> token=private-token\n已写入为 user 参数。' },
      ], design: { parts: [{ id: 'base', params: [{ name: 'width', value: 40, source: 'user' }] }] },
      build: { checks: [{ status: 'fail', message: 'private artifact path' }] } }));
  });
  server.listen(0, '127.0.0.1');
  t.after(() => server.close());
  await once(server, 'listening');
  const { stdout } = await promisify(execFile)(process.execPath, ['eval/capture.mjs', 'private-session-id', '--expected', 'No interference'], {
    cwd: new URL('../', import.meta.url), env: { ...process.env, HARNESS: `http://127.0.0.1:${(server.address() as AddressInfo).port}` },
  });
  const path = stdout.trim().replace(/^Private review draft: /, '');
  t.after(() => rm(dirname(path), { recursive: true, force: true }));
  assert.deepEqual(requests, ['GET /api/sessions/private-session-id']);
  assert.equal((await stat(path)).mode & 0o777, 0o600);
  const raw = await readFile(path, 'utf8');
  assert.doesNotMatch(raw, /example\.org|alice|private-|private tool|private artifact/);
  const draft = JSON.parse(raw);
  assert.deepEqual(draft.answers, ['Material -> steel', 'Account -> [credential]', 'base.width = 40']);
  assert.equal(draft.prompt, 'M6 bracket for [email]; [path]');
  assert.equal(draft.model, 'demo/model');
  assert.equal(draft.failureClass, 'check failure');
  assert.equal(draft.expected, 'No interference');
});
