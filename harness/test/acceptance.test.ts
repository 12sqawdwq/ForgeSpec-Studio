import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { once } from 'node:events';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import type { AddressInfo } from 'node:net';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { promisify } from 'node:util';

test('completed sessions are reconciled against the same frozen requirements, including checks that never ran', async t => {
  const cwd = new URL('../', import.meta.url);
  const dir = await mkdtemp(join(tmpdir(), 'acceptance-'));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const ids = ['positive', 'wrong', 'absent', 'skipped', 'empty', 'missing-input', 'unsupported', 'legacy', 'all-na', 'wrong-unit'];
  const req = { target: 'cover/base', condition: 'installed', basis: 'review drawing D3' };
  const na = { ...req, id: 'travel', notApplicable: 'Both parts are fixed.' };
  const requirements = [na, { ...req, id: 'stop', expected: { equals: true }, unit: 'bool' }, { ...req, id: 'offset', expected: { min: 3.5, max: 4.1 }, unit: 'mm' }];
  const scenarios = ids.map(id => ({ id, prompt: id, style: 'fixed', requirements: id === 'legacy' ? undefined : id === 'all-na' ? [na] : requirements, support: id === 'unsupported' ? 'missing' : 'supported' }));
  const input = join(dir, 'cases.json'), output = join(dir, 'out.json');
  await writeFile(input, JSON.stringify(scenarios));
  const server = createServer(async (req, res) => {
    if (req.url === '/api/health') return res.end(JSON.stringify({ model: 'fixture/model' }));
    if (req.method === 'POST') {
      let body = '';
      for await (const chunk of req) body += chunk;
      res.end(JSON.stringify({ id: JSON.parse(body).prompt }));
      return;
    }
    const id = req.url!.split('/').pop()!;
    const stop = { requirementId: 'stop', observed: id !== 'absent', unit: 'bool', source: 'assembly scan' };
    const offset = { requirementId: 'offset', observed: id === 'wrong' ? 4.2 : 3.5, unit: id === 'wrong-unit' ? 'cm' : 'mm', source: 'face distance' };
    const evidence = id === 'skipped' ? [offset] : id === 'missing-input' ? [offset, { requirementId: 'stop', missing: 'need section drawing' }] : [stop, offset];
    const packet = ['empty', 'legacy', 'all-na'].includes(id) ? undefined : { caseId: id, evidence };
    res.end(JSON.stringify({ id, phase: 'done', build: { checks: [], acceptanceEvidence: packet } }));
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(() => server.close());
  const exec = promisify(execFile);
  await exec(process.execPath, ['eval/run.mjs', input, output], { cwd, env: { ...process.env, ONLY: '', CONC: '10', REPEAT: '1', HARNESS: `http://127.0.0.1:${(server.address() as AddressInfo).port}` } });
  const rows = JSON.parse(await readFile(output, 'utf8'));
  const reports = new Map<string, typeof rows[number]['acceptance']>();
  for (const row of rows) {
    assert.equal(row.model, 'fixture/model');
    assert.match(row.commit, /^[a-f0-9]{40}$/);
    assert.equal(row.workflowComplete, true);
    assert.equal(row.pass, true);
    reports.set(row.id, row.acceptance);
  }
  assert.deepEqual([...reports].filter(([, r]) => r.engineeringPass).map(([id]) => id), ['positive']);
  for (const [id, statuses, tested] of [
    ['positive', ['proven', 'proven'], 2], ['wrong', ['proven', 'contradicted'], 2],
    ['absent', ['contradicted', 'proven'], 2], ['skipped', ['unverified', 'proven'], 1],
    ['empty', ['unverified', 'unverified'], 0], ['missing-input', ['unverified', 'proven'], 1],
    ['wrong-unit', ['proven', 'unverified'], 1],
  ] as const) {
    const report = reports.get(id);
    assert.deepEqual(report.results.map((r: { status: string }) => r.status), ['not_applicable', ...statuses]);
    assert.deepEqual(report.coverage, { tested, required: 2 });
  }
  assert.equal(reports.get('missing-input').results[1].reason, 'need section drawing');
  const { stdout } = await exec(process.execPath, ['eval/summarize.mjs', output], { cwd });
  assert.match(stdout, /Workflow completed: 10\/10; engineering pass: 1\/10; required relationships tested: 11\/16/);
});
