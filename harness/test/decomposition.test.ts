import assert from 'node:assert/strict';
import { test } from 'node:test';
import type { DesignSpec, ImageRef, PixelBox } from '../../contract/api.ts';
import { grounded, hydrateParamEvidence, imagePlanError } from '../src/evidence.ts';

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

test('ruler photo param spans inherit only an unambiguous axis from the exact observed feature', () => {
  const box: PixelBox = [10, 10, 50, 20];
  const e = { imageId: 'photo', box };
  const image: ImageRef = { id: e.imageId, name: 'photo', bytes: 1, mime: 'image/jpeg', observation: {
    model: 'fixture', kind: 'photo', width: 100, height: 100, view: { value: 'front', confidence: 1 }, summary: '',
    features: [{ kind: 'body', box }], texts: [], scaleRefs: [{ kind: 'ruler', description: 'metric rule', axis: 'x' }],
  } };
  const o = image.observation!;
  const images = [image];
  assert.deepEqual(hydrateParamEvidence(e, images), e);
  assert.equal(grounded({ ...e, axis: 'x' }, images), false);
  o.features[0].axis = 'y';
  assert.deepEqual(hydrateParamEvidence(e, images), { ...e, axis: 'y' });
  assert.equal(grounded({ ...e, axis: 'x' }, images), false);
  assert.equal(hydrateParamEvidence({ ...e, box: [10, 10, 51, 20] }, images).axis, undefined);
  o.texts.push({ box, text: '40', dimension: true });
  assert.equal(hydrateParamEvidence(e, images).axis, undefined);
  o.texts.pop();
  o.features.push({ kind: 'step', box, axis: 'x' });
  const design: DesignSpec = { name: 'body', assembly: { id: 'a', name: 'a', instances: [], mates: [] }, parts: [{
    id: 'body', name: 'body', family: 'block', kind: 'custom', interfaces: [], evidence: [e],
    params: [{ name: 'width_mm', label: 'W', value: null, required: false, source: 'missing', evidence: [e] }],
  }] };
  assert.equal(hydrateParamEvidence(e, images).axis, undefined);
  assert.match(imagePlanError(design, images, '')!, /ambiguous observed axes/);
  assert.equal(grounded({ ...e, axis: 'y' }, images), false);
  o.kind = 'drawing';
  assert.equal(imagePlanError(design, images, ''), undefined);
  assert.equal(hydrateParamEvidence(e, images).axis, undefined);
});
