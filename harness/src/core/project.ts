import { mkdirSync, readFileSync, realpathSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join, sep } from 'node:path';
import { isDeepStrictEqual } from 'node:util';
import type { Check, SessionState } from '../../../contract/api.ts';
import type { Store, StoredSession } from './store.ts';

const types: Record<string, string> = { 'model.glb': 'model/gltf-binary', 'model.step': 'application/step', 'model.stl': 'model/stl', 'drawing.svg': 'image/svg+xml', 'report.json': 'application/json' };
type Job = { jobId: string; revisionId: string | null; checks?: Check[] };
type Manifest = Omit<SessionState, 'design' | 'comments' | 'transcript'> & { format: 1; internal: StoredSession['internal']; jobs: Job[]; includeMessages: boolean };

function key(id: string) {
  if (typeof id !== 'string' || !/^[a-zA-Z0-9_-]+$/.test(id)) throw new Error('invalid project identifier');
  return id;
}

export function archivedArtifact(store: Store, id: string, job: string, name: string) {
  const data = store.projectFile(id, `artifacts/${job}/${name}`);
  return data && new Response(new Uint8Array(data), { headers: { 'content-type': types[name] } });
}

export async function exportProject(store: Store, id: string, dir: string, file: (job: string, name: string) => Promise<Response>, includeMessages = false) {
  const row = store.load(id);
  if (!row) throw new Error('session not found');
  const { design, comments, transcript, ...state } = row.state;
  const jobs = store.jobs(id).map(j => ({ ...j, checks: store.reviewedChecks(j.jobId) }));
  mkdirSync(dir);
  const write = (path: string, data: Buffer | string) => {
    mkdirSync(dirname(join(dir, path)), { recursive: true });
    writeFileSync(join(dir, path), data);
  };
  const json = (path: string, value: unknown) => write(path, JSON.stringify(value, null, 2) + '\n');
  try {
    json('session.json', { ...state, format: 1, internal: row.internal, jobs, includeMessages } satisfies Manifest);
    json('design.json', design);
    json('comments.json', comments);
    if (includeMessages) json('messages.json', { transcript, messages: row.messages });
    for (const r of state.revisions) json(`revisions/${key(r.id)}.json`, store.revision(id, r.id));
    for (const ref of state.images) write(`images/${key(ref.id)}`, store.imageFile(id, ref.id)!.data);
    const summary = [`# ${design?.name ?? 'ForgeSpec project'}`, '', state.prompt, '', `Head: ${state.head ?? 'none'}`];
    for (const job of jobs) {
      const prefix = `artifacts/${key(job.jobId)}/`;
      for (const name of Object.keys(types)) {
        const res = archivedArtifact(store, id, job.jobId, name) ?? await file(job.jobId, name);
        if (!res.ok) throw new Error(`cannot export ${prefix}${name} (${res.status})`);
        const bytes = Buffer.from(await res.arrayBuffer());
        write(prefix + name, bytes);
        if (name === 'report.json') {
          const report = JSON.parse(bytes.toString());
          summary.push('', `## Build ${job.jobId} (revision ${job.revisionId ?? 'unknown'})`, '', '### BOM', '');
          for (const r of report.bom ?? []) summary.push(`- ${r.qty} × ${r.designation ?? r.name} (${r.partId})`);
          summary.push('', '### Reviewed checks', '', ...(job.checks?.length ? job.checks.map(c => `- ${c.status}: ${c.id} — ${c.message}`) : ['No reviewed checks.']));
        }
      }
    }
    if (!jobs.length) summary.push('', 'No build, BOM or reviewed checks.');
    write('README.md', summary.join('\n') + '\n');
  } catch (err) {
    rmSync(dir, { recursive: true });
    throw err;
  }
}

export function importProject(store: Store, dir: string) {
  const root = realpathSync(dir);
  const read = (path: string) => {
    const actual = realpathSync(join(root, path));
    if (!actual.startsWith(root + sep)) throw new Error('project file outside directory');
    return readFileSync(actual);
  };
  const json = (path: string) => JSON.parse(read(path).toString());
  const { format, internal, jobs, includeMessages, ...session } = json('session.json') as Manifest;
  if (format !== 1) throw new Error('unknown project format');
  key(session.id);
  const { transcript, messages } = includeMessages ? json('messages.json') : { transcript: [], messages: [] };
  const state: SessionState = { ...session, design: json('design.json'), comments: json('comments.json'), running: false, transcript };
  const revisions = state.revisions.map((r, i) => {
    if (r.id !== `r${i + 1}`) throw new Error('invalid revision sequence');
    const entry = json(`revisions/${r.id}.json`) as NonNullable<ReturnType<Store['revision']>>;
    if (entry.revision.id !== r.id || entry.revision.parent !== r.parent || entry.revision.status !== r.status) throw new Error('revision mismatch');
    return entry;
  });
  const head = revisions.find(e => e.revision.id === state.head);
  if ((state.head && !head) || !isDeepStrictEqual(head?.snapshot.design ?? null, state.design)) throw new Error('head design mismatch');
  const build = state.build;
  if (build && !jobs.some(j => j.jobId === build.jobId && j.revisionId === (build.revisionId ?? null))) throw new Error('build binding mismatch');
  function* files(): Generator<[string, Buffer]> {
    for (const job of jobs) {
      if (job.revisionId !== null && !revisions.some(e => e.revision.id === job.revisionId)) throw new Error('unknown build revision');
      for (const name of Object.keys(types)) {
        const path = `artifacts/${key(job.jobId)}/${name}`;
        yield [path, read(path)];
      }
    }
    for (const ref of state.images) {
      const path = `images/${key(ref.id)}`;
      const bytes = read(path);
      if (bytes.length !== ref.bytes) throw new Error('image size mismatch');
      yield [path, bytes];
    }
  }
  store.restoreProject({ state, internal, messages }, revisions, jobs, files());
  return state;
}
