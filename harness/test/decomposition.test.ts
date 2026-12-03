import assert from 'node:assert/strict';
import { test } from 'node:test';

const { observeDesign, scoreDecomposition, decompositionTotals } = await import(new URL('../eval/decomposition.mjs', import.meta.url).href);
const port = (id: string, name: string) => ({ instanceId: id, interface: name });
function pair() {
  return { parts: [{ id: 'w', family: 'worm' }, { id: 'g', family: 'worm_wheel' }],
    assembly: { instances: [{ id: 'unit', assemblyId: 'sub', qty: 1 }, { id: 'wheel', partId: 'g', qty: 1 }],
      mates: [{ a: port('wheel', 'pitch'), b: port('unit', 'out'), type: 'mesh' }] },
    assemblies: [{ id: 'sub', instances: [{ id: 'drive', partId: 'w', qty: 1 }], mates: [], ports: [{ name: 'out', ...port('drive', 'pitch') }] }] };
}

test('pair evaluation resolves ports and copies; wrong ports, extras and missing parts cannot pass', () => {
  const design = pair();
  const score = () => scoreDecomposition({ id: 'P15-worm-pair', decompositionEvidence: observeDesign(design) });
  assert.deepEqual(decompositionTotals([score()]), { annotated: 1, correct: 5, tested: 5, required: 5 });
  design.assembly.instances[0].qty = 3;
  design.assemblies[0].ports[0].interface = 'bottom';
  assert.deepEqual(score().items.filter((i: { status: string }) => i.status !== 'correct').map((i: { status: string }) => i.status), ['extra', 'wrong_connection', 'extra']);
  design.assembly.mates = [];
  design.assembly.instances.pop();
  assert.deepEqual(decompositionTotals([score()]), { annotated: 1, correct: 1, tested: 5, required: 5 });
});

test('missing evidence, missing engineering inputs and absent annotations never earn points', () => {
  const old = scoreDecomposition({ id: 'P14-v-belt-drive', families: ['v_belt_pulley', 'v_belt', 'shaft'] });
  assert.deepEqual(decompositionTotals([old]), { annotated: 1, correct: 2, tested: 2, required: 4 });
  assert.ok(old.items.some((i: { kind: string; status: string }) => i.kind === 'input' && i.status === 'unverified'));
  assert.deepEqual(decompositionTotals([scoreDecomposition({ id: 'no-reference', families: ['shaft'] })]), { annotated: 0, correct: 0, tested: 0, required: 0 });
  const design = pair();
  design.assemblies[0].ports = [];
  assert.equal(observeDesign(design), null);
});
