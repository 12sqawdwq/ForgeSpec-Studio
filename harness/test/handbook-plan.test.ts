import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

test('offline plan counts the entire catalogue, including missing and partial cases', () => {
  const cwd = new URL('../../', import.meta.url);
  const suite = 'eval/handbook-suite.jsonl';
  const cases = readFileSync(new URL(suite, cwd), 'utf8').trim().split('\n').map(line => JSON.parse(line));
  const plan = (only: string) => JSON.parse(execFileSync(process.execPath, ['harness/eval/run.mjs', '--plan', suite], { cwd, env: { ONLY: only, REPEAT: '2', HARNESS: 'http://127.0.0.1:1' }, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] }));
  assert.deepEqual(plan('all'), { cases: cases.length, sessions: 2 * cases.length, parts: 23, ids: cases.map(c => c.id) });
  assert.deepEqual(plan('supported').ids, cases.filter(c => c.support === 'supported').map(c => c.id));
  assert.throws(() => plan(`${cases[0].id},unknown-case`), /unknown case ID/);
});
