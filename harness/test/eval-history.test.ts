import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { cpSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';

test('record compares like cohorts, rejects metric regressions and preserves missing cost', t => {
  const dir = mkdtempSync(join(tmpdir(), 'eval-history-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  cpSync(new URL('../eval/', import.meta.url), dir, { recursive: true });
  const rows = [{ commit: 'abcdef1', model: 'fixture', id: 'P11-oring-groove', run: 1, outcome: 'pass', pass: true, families: ['o_ring_piston'], built: true, checks: 4, failing: [], warnings: [{ id: 'w' }], toolCalls: 4, clarifyRounds: 1, usage: { input: 5, output: 2, cacheRead: 0, costUsd: 1 } }];
  const record = () => {
    writeFileSync(join(dir, 'run.json'), JSON.stringify(rows));
    return execFileSync(process.execPath, ['summarize.mjs', '--record', 'run.json'], { cwd: dir, encoding: 'utf8' });
  };
  assert.match(record(), /no matching baseline/);
  assert.match(readFileSync(join(dir, 'results/history.csv'), 'utf8'), /,1,1,1,1,1,0.75,4,1,1,0.5,1,1,1,2\n$/);
  rows[0].toolCalls = 5;
  assert.match(record(), /compared with abcdef1/);
  rows[0].families = [];
  rows[0].toolCalls = 7;
  Reflect.deleteProperty(rows[0], 'usage');
  assert.throws(record, (e: { status: number; stdout: string }) => e.status === 1 && /core_match: 1 -> 0.*tools: 5 -> 7.*usd: 1 -> n\/a/.test(e.stdout));
  rows[0].model = 'different';
  assert.match(record(), /no matching baseline/);
  rows[0].model = 'quantity-control';
  rows[0].families = ['o_ring_piston'];
  const graph = { counts: { o_ring_piston: 1 }, edges: {} };
  Object.assign(rows[0], { decompositionEvidence: graph });
  assert.match(record(), /no matching baseline/);
  graph.counts.o_ring_piston = 2;
  assert.throws(record, (e: { status: number; stdout: string }) => e.status === 1 && /decomposition: 1 -> 0.5/.test(e.stdout) && !/core_match:/.test(e.stdout));
});
