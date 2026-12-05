import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { join } from 'node:path';
import { test } from 'node:test';
import { createModels, validateToolArguments, type JsonObject } from '@earendil-works/pi-ai';
import { fauxProvider } from '@earendil-works/pi-ai/providers/faux';
import type { DesignSpec, ImageRef, PixelBox } from '../../contract/api.ts';
import { grounded, hydrateParamEvidence, imagePlanError } from '../src/core/evidence.ts';
import { GeometryClient } from '../src/core/geometry.ts';
import { DesignSession, newInternal, newState } from '../src/core/loop.ts';
import { Store } from '../src/core/store.ts';
import { createTools } from '../src/core/tools.ts';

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

test('3bf15a46: cite the verified horizontal span on card.width_mm, not in the gap or on length', async t => {
  const state = newState('card', 'Model the card as a flat plate envelope. Measure its horizontal outside width from the adjacent horizontal ruler; use only the photographed edges and ruler, not catalog sizes.', 'faux/test');
  const body: PixelBox = [1100, 548, 2227, 1424], scale: PixelBox = [1622, 1908, 2064, 2000];
  const e = { imageId: 'photo', box: body, axis: 'x' as const };
  const image: ImageRef = { id: 'photo', name: 'input.jpg', mime: 'image/jpeg', bytes: 1, observation: {
    model: 'recorded', kind: 'photo', width: 3072, height: 2304, view: { value: 'front', confidence: .95 }, summary: '',
    features: [{ kind: 'body', box: body, axis: 'x' }], texts: [], scaleRefs: [{ kind: 'ruler', description: 'adjacent ruler', box: scale, axis: 'x',
      check: { ok: true, ticks: [1623.76, 2065.72], lengthMm: 10, intervals: 10, graduationMm: 1, basis: 'verified ticks' } }],
  } };
  state.images.push(image);
  const geo = new GeometryClient('');
  t.mock.method(geo, 'standards', async () => ({ results: [] }));
  t.mock.method(geo, 'analyze', async (design: DesignSpec, images: ImageRef[]) => {
    const cwd = join(import.meta.dirname, '../../geometry');
    return JSON.parse(execFileSync(join(cwd, '.venv/bin/python'), ['-c', 'import json,sys; from forgespec_geo.analysis import analyze; print(json.dumps(analyze(*json.load(sys.stdin))))'], { cwd, input: JSON.stringify([design, images]), encoding: 'utf8' }));
  });
  const faux = fauxProvider(), models = createModels();
  models.setProvider(faux.provider);
  const tools = createTools(new DesignSession({ geo, store: new Store(':memory:'), model: { models, model: faux.getModel(), name: 'faux/test', thinkingLevel: 'off', toolCalling: true } }, state, newInternal()));
  const plan = (params: JsonObject[]) => ({ name: 'Envelope', parts: [{ id: 'card', kind: 'custom', family: 'plate', name: 'Card', evidence: [e], params }],
    instances: [{ id: 'i', partId: 'card', qty: 1 }], mates: [], imageGaps: [{ id: 'width', partId: 'card', message: 'Confirm the horizontal width', evidence: [e, { imageId: 'photo', box: scale }] }] });
  const call = (params: JsonObject[]) => tools.decompose.execute('d', validateToolArguments(tools.decompose, { id: 'd', type: 'toolCall', name: 'decompose', arguments: plan(params) }));
  const width = { name: 'width_mm', source: 'measured', evidence: [e] };
  const reject = async (params: JsonObject[], message: RegExp) => {
    const reply = await call(params);
    assert.equal(reply.isError, true);
    assert.match((reply.details as { summary: string }).summary, message);
  };
  await reject([], /card\.width_mm/);
  state.prompt = 'Measure card.width_mm from the adjacent ruler.';
  image.observation!.features[0].partId = 'observer_guess';
  await reject([], /card\.width_mm/);
  state.prompt = 'Measure outer_diameter_mm from the adjacent ruler.';
  await reject([], /card\.outer_diameter_mm/);
  state.prompt = 'Measure the horizontal width from the adjacent ruler.';
  await reject([{ ...width, name: 'length_mm' }], /card\.width_mm/);
  const refuseWidth = async (param: JsonObject, reason: RegExp) => {
    const reply = await call([param]);
    assert.ok(!reply.isError, JSON.stringify(reply.content));
    const field = state.design!.parts[0].params.find(p => p.name === 'width_mm')!;
    assert.deepEqual([field.source, field.value ?? null, field.measurement?.samples], ['missing', null, []]);
    assert.match(field.measurement!.rejected!.join(' '), reason);
  };
  await refuseWidth({ ...width, value: 25.5 }, /never a number/);
  await refuseWidth({ ...width, evidence: [{ ...e, axis: 'y' }] }, /exact observed/);
  await refuseWidth({ ...width, evidence: [{ ...e, box: [1101, 548, 2227, 1424] }] }, /exact observed/);
  await refuseWidth({ ...width, evidence: [{ ...e, box: scale }] }, /exact observed/);
  const ref = image.observation!.scaleRefs[0], check = ref.check;
  ref.check = { ok: false, reason: 'unreadable' };
  await refuseWidth(width, /pixel-verified ruler/);
  ref.check = check;
  const set = { partId: 'card', name: 'width_mm', value: 25.5 };
  assert.equal((await tools.set_params.execute('s', { changes: [set] })).isError, true);
  assert.equal((await tools.set_params.execute('s', { changes: [{ ...set, source: 'measured' }] })).isError, true);
  for (const param of [width, { ...width, value: null }]) {
    const reply = await call([param]);
    assert.ok(!reply.isError, JSON.stringify(reply.details));
    const p = state.design!.parts[0].params.find(p => p.name === 'width_mm')!;
    const samples = p.measurement!.samples;
    assert.equal(samples.length, 0); // This recorded observation contains no pixel check of the card edges.
    assert.equal(p.source, 'missing');
  }
  state.images.push({ ...image, id: 'print', observation: { ...image.observation!, kind: 'drawing' } });
  assert.equal((await tools.set_params.execute('s', { changes: [set] })).isError, true);
  assert.equal(state.design!.parts[0].params.find(p => p.name === 'width_mm')!.source, 'missing');
  state.images.pop();
  image.observation!.features[0].edgeCheck = { ok: true, ends: [1110, 2215] };
  ref.userPlaneFeatureBoxes = [body];
  const unsupported: JsonObject[] = [{ ...width, name: 'length_mm', evidence: [{ ...e, axis: 'y' }] }, { name: 'length_mm', value: 90 }];
  for (const length of unsupported) {
    const reply = await call([length, width]);
    assert.ok(!reply.isError, JSON.stringify(reply.content));
    const params = state.design!.parts[0].params;
    const w = params.find(p => p.name === 'width_mm')!, l = params.find(p => p.name === 'length_mm')!;
    assert.equal(w.source, 'measured');
    assert.ok(Math.abs(Number(w.value) - 25.0023) < .001);
    assert.deepEqual([l.source, l.value ?? null, l.measurement?.samples], ['missing', null, []]);
  }
});
