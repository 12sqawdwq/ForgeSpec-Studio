// Run from harness after installing its dependencies and the geometry virtualenv.
import assert from 'node:assert/strict';
import { execFile, execFileSync } from 'node:child_process';
import { promisify } from 'node:util';
import { fileURLToPath } from 'node:url';
import { dirname } from 'node:path';
import { mkdtempSync, readFileSync, readdirSync, existsSync, writeFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { serve } from '@hono/node-server';
import { createModels } from '@earendil-works/pi-ai';
import { fauxProvider, fauxAssistantMessage, fauxToolCall, fauxText } from '@earendil-works/pi-ai/providers/faux';
import { createHarness } from '../src/core/harness.ts';
import { startGeometry } from '../src/core/geometry.ts';
import { Store } from '../src/core/store.ts';
import { createApp } from '../src/server.ts';
import { reconcile } from './acceptance.mjs';

const cases = JSON.parse(readFileSync(new URL('../../eval/acceptance/m8-catalog.json', import.meta.url)));
const dir = mkdtempSync(join(tmpdir(), 'm8-replay-'));
const out = process.argv[2];
if (!out) throw new Error('usage: node eval/m8-replay.mjs observations.json');
process.env.FORGESPEC_GEOMETRY_DATA = dir;
const { geo, close } = await startGeometry();
const rows = [];
const jobs = () => (existsSync(join(dir, 'jobs')) ? readdirSync(join(dir, 'jobs')).sort() : []);
function decomposition({ id, prompt }) {
  const part = (family, values) => ({
    id: family,
    name: family,
    family,
    kind: 'custom',
    params: Object.entries(values).map(([name, value]) => ({ name, value })),
  });
  const parts = id.startsWith('M1')
    ? [part('bearing_unit', {})]
    : id.startsWith('M2')
      ? [
          part('spline_joint', {
            designation: '6x26x30x6',
            series: prompt.includes('medium') ? 'medium' : 'light',
            shaft_length_mm: 80,
            hub_length_mm: 40,
            hub_outer_diameter_mm: 50,
            hub_heat_treated: 'yes',
            fit_type: 'sliding',
          }),
        ]
      : id.startsWith('M3')
        ? [
            part('linear_rail', { designation: '20', length_mm: 600, rail_height_mm: 18 }),
            part('linear_carriage', {
              designation: '20',
              carriage_length_mm: 70,
              rail_height_mm: 18,
              bottom_clearance_mm: 4,
            }),
          ]
        : [part('shoe_brake', { diameter_mm: 200, stock_mm: 14, shoe_angle_deg: 70, spring_turns: 12, thruster_x_mm: 240 })];
  return {
    name: 'assembly',
    parts,
    instances: parts.map((p) => ({ id: p.id, partId: p.id, qty: 1 })),
    mates:
      parts.length === 1
        ? []
        : [
            {
              id: 'slide',
              type: 'prismatic',
              a: { instanceId: 'linear_rail', interface: 'slide' },
              b: { instanceId: 'linear_carriage', interface: 'slide' },
              ...(prompt.includes('+120') ? { offset: 120 } : {}),
            },
          ],
  };
}
const op = (name, args = {}) => fauxAssistantMessage(fauxToolCall(name, args), { stopReason: 'toolUse' });
async function replay(c, transport) {
  const faux = fauxProvider(),
    models = createModels();
  models.setProvider(faux.provider);
  faux.setResponses([
    op('decompose', decomposition(c)),
    op('analyze_gaps'),
    op('build'),
    op('check'),
    ...Array.from({ length: 5 }, () => fauxAssistantMessage(fauxText('No further design changes.'))),
  ]);
  const deps = {
    geo,
    store: new Store(join(dir, `${c.id}-${transport}.db`)),
    model: { models, model: faux.getModel(), name: 'faux/test', thinkingLevel: 'off', toolCalling: true },
  };
  const h = createHarness(deps),
    api = createApp(deps);
  const server = transport === 'http' ? serve({ fetch: api.app.fetch, hostname: '127.0.0.1', port: 0 }) : null;
  if (server && !server.listening) await new Promise((resolve) => server.once('listening', resolve));
  let path = '/api/sessions';
  async function request(suffix, body, core) {
    if (!server) return core();
    const r = await fetch(
      `http://127.0.0.1:${server.address().port}${path}${suffix}`,
      body === undefined
        ? {}
        : { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) },
    );
    const text = await r.text();
    if (!r.ok) throw Error(`${r.status}: ${text}`);
    return text ? JSON.parse(text) : null;
  }
  const row = { caseId: c.id, transport, prompt: c.prompt };
  rows.push(row);
  try {
    const before = jobs(),
      start = Date.now();
    const body = { prompt: c.prompt, requiresApproval: true };
    const { id } = await request('', body, () => h.createSession(body));
    path += '/' + id;
    await (server ? api : h).idle();
    const state = () => request('', undefined, () => h.getSession(id));
    const revision = (r) => request(`/revisions/${r}`, undefined, () => h.revision(id, r));
    const s = await state();
    const rev = s.head && (await revision(s.head));
    const checks = s.build?.checks ?? [];
    Object.assign(row, {
      id: c.id,
      run: transport,
      sessionId: id,
      style: c.style,
      model: s.model,
      ms: Date.now() - start,
      toolCalls: s.transcript.filter((e) => e.tool).length,
      built: !!s.build,
      checks: checks.length,
      failing: checks.filter((x) => x.status === 'fail'),
      warnings: checks.filter((x) => x.status === 'warn'),
      workflowComplete: s.phase === 'done',
    });
    row.pass = !!s.build && checks.length > 0 && checks.every((x) => x.status === 'pass');
    row.outcome = s.error ? 'error' : row.pass ? 'pass' : s.build ? 'checks_fail' : s.phase;
    Object.assign(row, {
      phase: s.phase,
      tools: s.transcript.filter((e) => e.tool).map((e) => e.tool),
      error: s.error,
      gaps: s.gaps,
      questions: s.questions,
      head: s.head,
      selection: rev?.selection,
      requiredChecks: rev?.requiredChecks,
      design: rev?.design,
      build: s.build,
      newJobs: jobs().filter((j) => !before.includes(j)),
    });
    if (server) {
      const { stdout } = await promisify(execFile)(process.execPath, [join(import.meta.dirname, 'capture.mjs'), id], {
        env: { ...process.env, HARNESS: `http://127.0.0.1:${server.address().port}` },
      });
      const draft = stdout.trim().split('Private review draft: ')[1];
      row.capture = JSON.parse(readFileSync(draft));
      rmSync(dirname(draft), { recursive: true, force: true });
    }
    const evidence = [];
    if (s.build) {
      const family = c.id.slice(0, 2),
        job = s.build.jobId;
      let observed;
      if (family === 'M4') {
        const check = checks.find((check) => check.id === 'shoe_brake:shoe_contacts_wheel');
        if (check?.status === 'pass' || check?.status === 'fail') observed = check.status === 'pass';
      } else {
        row.step = JSON.parse(
          execFileSync(fileURLToPath(new URL('../../geometry/.venv/bin/python', import.meta.url)), [
            join(import.meta.dirname, 'm8-inspect.py'),
            family,
            join(dir, 'jobs', job, 'model.step'),
          ]),
        );
        if (family === 'M1')
          observed =
            row.step.verticalBores.length === 2 && row.step.verticalBores.every(([x, d]) => Math.abs(x) === 68 && d === 13);
        if (family === 'M2')
          observed =
            row.step.profiles.length === 2 &&
            row.step.profiles.every(
              (p) => p.minor === 26 && p.major === 30 && p.widths.length === 6 && p.widths.every((w) => w === 6),
            );
        if (family === 'M3') observed = row.step.offsetMm;
      }
      const requirementId = { M1: 'bolt-fit', M2: 'spline-profile', M3: 'offset', M4: 'closed-contact' }[family];
      if (observed !== undefined)
        evidence.push({
          requirementId,
          observed,
          unit: family === 'M3' ? 'mm' : 'bool',
          source: job + (family === 'M4' ? ':shoe_contacts_wheel' : ':model.step'),
        });
    }
    row.acceptance = reconcile(c, { caseId: c.id, evidence });
    row.acceptance.engineeringPass &&= row.pass && !s.gaps.some((g) => g.required);
    assert.ok(!s.error, s.error);
    const reject = c.id.endsWith('negative') && !c.id.startsWith('M4');
    if (reject) {
      assert.deepEqual(row.newJobs, []);
      assert.equal(s.build, null);
      assert.equal(s.phase, 'clarify');
      assert.match(
        JSON.stringify(s.gaps),
        c.id.startsWith('M1') ? /M14.*M12/ : c.id.startsWith('M2') ? /medium.*light/ : /assembly:slide-offset/,
      );
      if (c.id.startsWith('M3')) assert.equal(rev.selection.chosen.row, '20');
      else assert.equal(s.head, null);
    } else {
      assert.ok(row.newJobs.includes(s.build.jobId));
      assert.equal(s.build.revisionId, s.head);
      assert.ok(rev.selection.requirements.length);
      assert.equal(
        rev.selection.chosen.row,
        { M1: 'UCP 208', M2: '6x26x30x6', M3: '20', M4: 'YWZ4-200/E23' }[c.id.slice(0, 2)],
      );
      assert.equal(row.acceptance.results[0].status, 'proven');
      assert.deepEqual(
        s.build.checks.filter((x) => x.status !== 'pass'),
        [],
      );
    }
    const author = { kind: 'user', id: 'reviewer' };
    if (c.id.startsWith('M4')) {
      const review = (b) => request('/review', b, () => h.review(id, b));
      const b = { revisionId: s.head, jobId: s.build.jobId, author, decision: 'approve' };
      const contact = `${rev.design.parts[0].id}:shoe_contacts_wheel`;
      assert.ok(s.build.checks.some((x) => x.id === contact && x.status === 'pass'));
      const obligations = [{ requirementId: 'closed-contact', checkId: contact }];
      if (c.id.endsWith('negative')) obligations.push({ requirementId: 'release-clearance', checkId: null });
      assert.deepEqual(rev.requiredChecks, obligations);
      if (obligations.length === 2) {
        await assert.rejects(review(b), (e) => {
          row.review = e.message;
          return /unverified requirements: release-clearance/.test(e.message);
        });
        assert.ok(!(await state()).build.signOff);
      } else {
        await review(b);
        row.signOff = (await state()).build.signOff;
        assert.equal(row.signOff.jobId, b.jobId);
        assert.equal(row.signOff.revisionId, b.revisionId);
        assert.deepEqual(row.signOff.author, author);
        assert.ok(row.signOff.at);
        const edit = {
          baseRevision: s.head,
          author: 'reviewer',
          reason: 'Rename closed brake',
          operations: [
            {
              op: 'replace',
              collection: 'parts',
              id: rev.design.parts[0].id,
              value: { ...rev.design.parts[0], name: 'Inspected brake' },
            },
          ],
        };
        await request('/cad-edits', edit, () => h.cadEdit(id, edit));
        let next = await state();
        if (next.head === s.head && next.revisions.at(-1).status === 'proposed') {
          const pid = next.revisions.at(-1).id;
          await request(`/proposals/${pid}/accept`, { author: 'reviewer' }, () => h.decide(id, pid, 'reviewer', true));
          next = await state();
        }
        assert.notEqual(next.head, s.head);
        assert.ok(!next.build?.signOff);
        await assert.rejects(review({ ...b, revisionId: next.head }), (e) => {
          row.oldJob = { head: next.head, reason: e.message };
          return /not reviewing this revision and build/.test(e.message);
        });
      }
    }
    if (c.id === 'M1-negative') {
      const q = s.questions[0],
        answers = { answers: [{ questionId: q.id, value: q.options[0].value }] };
      await request('/answers', answers, () => h.answer(id, answers));
      const pending = await state(),
        pid = pending.revisions.at(-1).id;
      assert.equal(pending.head, s.head);
      assert.equal(pending.build, null);
      assert.equal(pending.revisions.at(-1).status, 'proposed');
      await request(`/proposals/${pid}/accept`, { author: 'reviewer' }, () => h.decide(id, pid, 'reviewer', true));
      const accepted = await state(),
        applied = await revision(pid);
      row.substitution = {
        proposal: pid,
        base: s.head,
        head: accepted.head,
        job: accepted.build?.jobId,
        checks: accepted.build?.checks,
        consent: applied.selection.confirmedSubstitution,
      };
      assert.equal(accepted.build?.revisionId, pid);
      assert.ok(accepted.build.checks.length && accepted.build.checks.every((x) => x.status === 'pass'));
      assert.deepEqual(row.substitution.consent, {
        original: { thread: 'M14' },
        accepted: { thread: 'M12' },
        author,
        baseRevision: s.head,
      });
      assert.equal(accepted.head, pid);
      assert.ok(!accepted.build?.signOff && !accepted.approval);
    }
  } catch (e) {
    row.failure = e.stack;
    process.exitCode = 1;
  } finally {
    if (server) await new Promise((resolve) => server.close(resolve));
    console.log(c.id, transport, row.phase, row.failure?.split('\n')[0] ?? 'ok');
  }
}
try {
  for (const c of cases) {
    for (const route of ['core', 'http']) await replay(c, route);
    const [a, b] = rows.slice(-2);
    const outcome = (r) => [
      r.phase,
      r.selection,
      r.gaps,
      r.requiredChecks,
      r.build?.checks.map(({ id, status }) => [id, status]),
    ];
    assert.deepEqual(outcome(a), outcome(b));
  }
} finally {
  writeFileSync(out, JSON.stringify(rows, null, 2) + '\n');
  await close();
  rmSync(dir, { recursive: true, force: true });
}
