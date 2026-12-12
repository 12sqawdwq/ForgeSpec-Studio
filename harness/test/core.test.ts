import assert from "node:assert/strict";
import { existsSync, mkdtempSync, readFileSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { DatabaseSync } from "node:sqlite";
import { test } from "node:test";
import { GeometryClient, startGeometry } from "../src/core/geometry.ts";
import type { DrawingTable } from "../src/core/drawings.ts";
import { createHarness } from "../src/core/harness.ts";
import { loadModelRoles } from "../src/core/model.ts";
import { Store } from "../src/core/store.ts";

test("reviewed callouts follow sheet hashes and keep partial answers across reloads", async t => {
  const dir = mkdtempSync(join(tmpdir(), "reviewed-hub-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const path = join(dir, "draft.json");
  const table: DrawingTable = JSON.parse(readFileSync(join(import.meta.dirname, "../../geometry/tests/fixtures/drawing_table_synthetic.json"), "utf8"));
  table.status = "draft";
  table.clarifications.unshift({ id: "length", kind: "unreadable", rows: ["SYN-101:length:25"], message: "Read length",
    resolution: { action: "set", by: "reviewer", at: new Date().toISOString(), text: "25±0.1" } });
  writeFileSync(path, JSON.stringify(table));
  t.mock.property(process, "env", { ...process.env, FORGESPEC_REVIEWED_HUB_TABLE: path });
  const deps = { geo: new GeometryClient("http://localhost"), store: new Store(join(dir, "sessions.db")), ...loadModelRoles(dir, {}) };
  const h = createHarness(deps);
  const images = table.drawings.reverse().map(({ image: { file } }) => ({ name: file, mime: "image/png",
    data: readFileSync(join(import.meta.dirname, "fixtures/drawings", file), "base64") }));
  const { id } = h.createSession({ images });
  await h.idle();
  const state = h.getSession(id);
  assert.deepEqual(state.questions[0].regions, [{ imageId: state.images.find(i => i.name === "syn-101-bushing.png")!.id, box: [119, 84, 238, 118] }]);
  assert.throws(() => h.answer(id, { answers: [{ questionId: "length", value: "26" }] }), /公称尺寸/);
  h.answer(id, { answers: [{ questionId: "length", value: "25±0.2", note: "Check before release" }] });
  const reopened = createHarness(deps);
  assert.equal(reopened.getSession(id).phase, "clarify");
  reopened.answer(id, { acceptRecommended: true });
  const saved = deps.store.load(id)!.internal.hubTable!;
  assert.equal(saved.status, "confirmed");
  assert.equal(saved.rows.find(r => r.id === "SYN-101:length:25")?.tolerance?.upper, 0.2);
  assert.equal(saved.clarifications[0].resolution?.note, "Check before release");
});

test("opening a legacy database twice imports one revision and preserves the session", t => {
  const dir = mkdtempSync(join(tmpdir(), "forgespec-migration-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const file = join(dir, "sessions.db"), db = new DatabaseSync(file);
  db.exec("CREATE TABLE sessions (id TEXT PRIMARY KEY, prompt TEXT, phase TEXT, state TEXT, internal TEXT, messages TEXT, created_at TEXT, updated_at TEXT); CREATE TABLE builds(job_id TEXT PRIMARY KEY,session_id TEXT)");
  const design = { name: "fixture", parts: [], assembly: { id: "a", name: "top", instances: [], mates: [] } };
  db.prepare("INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?)").run("legacy", "design", "done", JSON.stringify({ id: "legacy", design, gaps: [] }), '{"suggestions":[]}', '[]', "t0", "t1");
  db.exec("INSERT INTO builds VALUES('old-job','legacy')");
  db.close();
  for (let i = 0; i < 2; i++) {
    const store = new Store(file);
    assert.deepEqual(store.load("legacy")!.state.revisions.map(r => r.id), ["r1"]);
    assert.deepEqual(store.revision("legacy", "r1")?.snapshot.design, design);
    assert.equal(store.buildSession("old-job"), "legacy");
    assert.equal(store.buildRevision("old-job"), undefined);
  }
});

test("a headless client can subscribe to a standard-part build and reopen the completed session", async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "forgespec-core-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  t.mock.property(process, "env", { ...process.env, FORGESPEC_GEOMETRY_DATA: dir });
  const { geo, close } = await startGeometry();
  try {
    const deps = { geo, store: new Store(join(dir, "sessions.db")), ...loadModelRoles(dir, {}) };
    const harness = createHarness(deps);
    const { id } = harness.createSession({ prompt: "M10x50 六角头螺栓 8.8 级" });
    let done = false;
    const off = harness.subscribe(id, (e) => { if (e.type === "state" && e.state.phase === "done") done = true; });
    await harness.idle();
    off();
    assert.ok(done);
    const saved = createHarness(deps).getSession(id);
    assert.equal(saved.design?.parts[0].standard?.designation, "M10x50");
    assert.ok(saved.build?.jobId);
  } finally {
    await close();
  }
  await assert.rejects(geo.health());
});

test('a project reopens offline with the original selection, comment anchor and build evidence', async t => {
  const dir = mkdtempSync(join(tmpdir(), 'forgespec-project-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  t.mock.property(process, 'env', { ...process.env, FORGESPEC_GEOMETRY_DATA: dir });
  const { geo, close } = await startGeometry();
  t.after(close);
  const deps = { geo, store: new Store(join(dir, 'original.db')), ...loadModelRoles(dir, {}) };
  let h = createHarness(deps);
  const { id } = h.createSession({ prompt: 'GB/T 5782 M10x50 bolt', requiresApproval: true });
  await h.idle();
  const [q] = h.getSession(id).questions;
  await h.answer(id, { answers: [{ questionId: q.id, value: q.options[0].value }] });
  const selected = await h.decide(id, 'r1', 'Mae', true);
  const author = { kind: 'user', id: 'Mae' } as const;
  const comment = h.addComment(id, { author, anchor: { partId: selected.design!.parts[0].id, point: [1,2,3] }, text: 'Inspect the seat' });
  const row = deps.store.load(id)!;
  deps.store.commit(row.state, row.internal, row.messages, { author, baseRevision: selected.head, reason: 'Require released-pose evidence', requiredChecks: [{ requirementId: 'release', checkId: null }] });
  h = createHarness(deps);
  await h.build(id);
  await h.idle();
  h.replyComment(id, comment.id, { author, text: 'Still needs verification' });
  const state = h.getSession(id), jobId = state.build!.jobId;
  const approve = { decision: 'approve', revisionId: state.head!, jobId, author } as const;
  assert.throws(() => h.review(id, approve), /unverified requirements: release/);
  assert.notEqual(comment.revision, state.head);
  assert.notEqual(selected.build!.jobId, jobId);
  const project = join(dir, 'bolt.forgespec');
  await h.exportProject(id, project);
  assert.equal(existsSync(join(project, 'messages.json')), false);
  assert.match(readFileSync(join(project, 'README.md'), 'utf8'), /M10x50/i);
  const originals = new Map<string, Buffer>();
  for (const j of [selected.build!.jobId, jobId]) for (const name of ['model.step', 'model.glb', 'model.stl', 'drawing.svg', 'report.json']) {
    originals.set(`${j}/${name}`, Buffer.from(await (await geo.file(j, name)).arrayBuffer()));
  }
  await close();
  const store = new Store(join(dir, 'fresh.db')), offline = createHarness({ ...deps, store });
  const report = join(project, 'artifacts', jobId, 'report.json');
  renameSync(report, report + '.missing');
  assert.throws(() => offline.importProject(project), /ENOENT/);
  assert.deepEqual(offline.listSessions(), []);
  renameSync(report + '.missing', report);
  offline.importProject(project);
  assert.throws(() => offline.importProject(project), /already exists/);
  rmSync(project, { recursive: true });
  const reopened = offline.getSession(id);
  assert.deepEqual(reopened.design, state.design);
  assert.deepEqual(reopened.comments, state.comments);
  assert.deepEqual(reopened.transcript, []);
  assert.deepEqual(store.load(id)!.messages, []);
  const r1 = offline.revision(id, comment.revision);
  assert.deepEqual(r1, h.revision(id, 'r1'));
  assert.ok(r1.selection?.chosen.row && r1.selection.catalogVersion && r1.selection.requirements.length);
  assert.deepEqual(r1.selection.confirmedSubstitution, { original: { standard: 'GB/T 5782' }, accepted: { standard: 'ISO 4017' }, author, baseRevision: null });
  assert.deepEqual(store.jobs(id), deps.store.jobs(id));
  for (const [path, bytes] of originals) {
    const [job, name] = path.split('/');
    const artifact = await offline.artifact(id, job, name);
    assert.deepEqual(Buffer.from(await artifact!.res.arrayBuffer()), bytes);
  }
  assert.throws(() => offline.review(id, approve), /unverified requirements: release/);
});
