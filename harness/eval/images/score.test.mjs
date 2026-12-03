import assert from 'node:assert/strict';
import { test } from 'node:test';
import { scoreImage } from '../image-score.mjs';

test('a correct default size, a missing reading and a passing CAD check are distinct outcomes', () => {
  const truth = { printed: ['12', '120'], parts: [{ family: 'shaft', mm: { length_mm: 120, diameter_mm: 12 } }] };
  const images = ['a', 'b', 'c', 'd'].map(id => ({ id, observation: { texts: [{ text: '120 mm' }] } }));
  const state = { images, design: { parts: [{ family: 'shaft', params: [{ name: 'length_mm', value: 120, source: 'default' }] }] },
    build: { checks: [{ id: 'assembly:interference', status: 'pass' }, { id: 'input:a:mask', status: 'pass' },
      ...['b','c','d'].map(id => ({ id: `input:${id}:review:match`, status: 'pass' })),
      { id: 'input:c:insufficient', status: 'warn' }, { id: 'input:d:shape', status: 'fail' }] } };
  const r = scoreImage(truth, state);
  assert.deepEqual(r.callouts.map(x => x.read), [false, true]);
  assert.deepEqual(r.dimensions.map(d => [d.errorMm, d.source, d.samples.length]), [[0, 'default', 0], [null, null, 0]]);
  assert.deepEqual(r.views.map(v => v.verdict), ['insufficient', 'match', 'insufficient', 'mismatch']);
});
