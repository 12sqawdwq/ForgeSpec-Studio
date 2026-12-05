import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const cases = JSON.parse(readFileSync(new URL('../../eval/acceptance/m8-catalog.json', import.meta.url), 'utf8'));
const deltas = [
  ['M1', 'M14', 'M12'],
  ['M2', 'medium series', 'light series'],
  ['M3', 'not specified; do not assume a position', '+120 mm along the positive slide axis'],
  ['M4', ' Also verify release clearance in the released pose.', ''],
];

test('each control changes only the disputed input; reviewer criteria are not observations', () => {
  assert.deepEqual(cases.map((c: { id: string }) => c.id).sort(), deltas.flatMap(([id]) => [`${id}-control`, `${id}-negative`]));
  for (const [id, from, to] of deltas) {
    const [negative, control] = ['negative', 'control'].map(role => cases.find((c: { id: string }) => c.id === `${id}-${role}`));
    assert.ok(negative.prompt.includes(from));
    assert.equal(negative.prompt.replace(from, to), control.prompt);
    assert.equal(negative.style, control.style);
    for (const c of [negative, control]) {
      assert.deepEqual(Object.keys(c).sort(), ['id', 'prompt', 'requirements', 'style']);
      assert.ok(c.requirements.length > 0);
      for (const r of c.requirements) {
        assert.ok(r.expected && r.basis && r.target && r.condition && r.unit);
        assert.ok(!('observed' in r || 'status' in r || 'evidence' in r));
      }
    }
  }
  const brake = cases.find((c: { id: string }) => c.id === 'M4-negative');
  assert.deepEqual(brake.requirements.map((r: { condition: string }) => r.condition), ['closed', 'released']);
});
