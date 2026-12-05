// SQLite persistence (node:sqlite): session state, harness bookkeeping, and the agent transcript.
// Session images are files under <dir of the database>/images/<sessionId>/, with their metadata here.
import { randomUUID } from "node:crypto";
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { DatabaseSync } from "node:sqlite";
import type { AgentMessage } from "@earendil-works/pi-agent-core";
import type { Check, CheckedImage, ImageRef, Phase, SessionState, Revision, RevisionEdit, RevisionSummary } from "../../../contract/api.ts";
import { designDiff, StaleRevision } from "./revisions.ts";
import type { Internal } from "./loop.ts";

export interface StoredSession {
  state: SessionState;
  internal: Internal;
  messages: AgentMessage[];
}

export class Store {
  private db: DatabaseSync;
  private imageDir: string;

  constructor(path: string) {
    if (path !== ":memory:") mkdirSync(dirname(path), { recursive: true });
    this.imageDir = path === ":memory:" ? mkdtempSync(join(tmpdir(), "forgespec-images-")) : join(dirname(path), "images");
    this.db = new DatabaseSync(path);
    this.db.exec(`
      CREATE TABLE IF NOT EXISTS project_files (session_id TEXT, path TEXT, data BLOB NOT NULL, PRIMARY KEY(session_id,path));
      CREATE TABLE IF NOT EXISTS sessions (
        id TEXT PRIMARY KEY, prompt TEXT NOT NULL, phase TEXT NOT NULL,
        state TEXT NOT NULL, internal TEXT NOT NULL, messages TEXT NOT NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS builds (job_id TEXT PRIMARY KEY, session_id TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS revisions (session_id TEXT NOT NULL, seq INTEGER NOT NULL, revision TEXT NOT NULL, snapshot TEXT NOT NULL, PRIMARY KEY(session_id,seq));
      CREATE TABLE IF NOT EXISTS reviewed_checks (job_id TEXT PRIMARY KEY, checks TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS images (
        id TEXT PRIMARY KEY, session_id TEXT NOT NULL, seq INTEGER NOT NULL, name TEXT NOT NULL, mime TEXT NOT NULL,
        bytes INTEGER NOT NULL, role TEXT, created_at TEXT NOT NULL);`);
    this.db.exec("BEGIN IMMEDIATE");
    try {
      if (!this.db.prepare("PRAGMA table_info(builds)").all().some(c => c.name === "revision_id"))
        this.db.exec("ALTER TABLE builds ADD COLUMN revision_id TEXT");
      for (const row of this.db.prepare("SELECT state, internal, updated_at FROM sessions WHERE json_type(state,'$.head') IS NULL").all()) {
        const state: SessionState = JSON.parse(String(row.state));
        const summary: RevisionSummary = { id: "r1", parent: null, reason: "Imported session", author: { kind: "system", id: "migration" }, status: "applied", at: String(row.updated_at) };
        state.head = summary.id;
        state.revisions = [summary];
        this.insertRevision(state, JSON.parse(String(row.internal)), 1, { ...summary, changes: designDiff(null, state.design) });
        this.db.prepare("UPDATE sessions SET state=? WHERE id=?").run(JSON.stringify(state), state.id);
      }
      this.db.exec("COMMIT");
    } catch (err) {
      this.db.exec("ROLLBACK");
      throw err;
    }
  }

  private insertRevision(state: SessionState, internal: Internal, seq: number, revision: Revision) {
    const snapshot = { design: state.design, gaps: state.gaps, suggestions: internal.suggestions };
    this.db.prepare("INSERT INTO revisions VALUES (?,?,?,?)").run(state.id, seq, JSON.stringify(revision), JSON.stringify(snapshot));
  }

  revision(id: string, rev: string) {
    if (!/^r[1-9]\d*$/.test(rev)) return undefined;
    const row = this.db.prepare("SELECT revision,snapshot FROM revisions WHERE session_id=? AND seq=?").get(id, Number(rev.slice(1)));
    if (!row) return undefined;
    return { revision: JSON.parse(String(row.revision)) as Revision, snapshot: JSON.parse(String(row.snapshot)) as Pick<SessionState, 'design'|'gaps'> & Pick<Internal,'suggestions'> };
  }

  commit(state: SessionState, internal: Internal, messages: AgentMessage[], edit: RevisionEdit, jobId?: string, forceRevision = false, proposal?: { live: SessionState; substitution?: Revision['substitution'] } | { id: string; accept: boolean }) {
    this.db.exec("BEGIN IMMEDIATE");
    try {
      const row = this.db.prepare("SELECT seq FROM revisions WHERE session_id=? ORDER BY seq DESC LIMIT 1").get(state.id);
      const seq = Number(row?.seq ?? 0);
      const parent = state.head;
      if (parent !== edit.baseRevision || seq !== state.revisions.length) throw new StaleRevision("base revision is no longer head");
      const previous = parent ? this.revision(state.id, parent)! : null;
      const changes = designDiff(previous?.snapshot.design ?? null, JSON.parse(JSON.stringify(state.design)));
      const next = { ...state, revisions: [...state.revisions] };
      const inherited = previous?.revision.requiredChecks ?? [];
      const mappings = new Map(inherited.map(r => [r.requirementId, r]));
      for (const r of edit.requiredChecks ?? []) mappings.set(r.requirementId, r);
      const requiredChecks = [...mappings.values()];
      const requirementsChanged = requiredChecks.length !== inherited.length || inherited.some(r => mappings.get(r.requirementId)?.checkId !== r.checkId);
      if (proposal && 'id' in proposal) {
        const entry = this.revision(state.id, proposal.id);
        if (entry?.revision.status !== 'proposed' || (proposal.accept && entry.revision.parent !== parent)) throw new StaleRevision('proposal is stale or already decided');
        const status = proposal.accept ? 'applied' : 'rejected';
        const revision: Revision = { ...entry.revision, status, decision: { author: edit.author, baseRevision: parent, accepted: proposal.accept } };
        const index = Number(proposal.id.slice(1));
        if (proposal.accept) {
          next.head = proposal.id;
          revision.selection = edit.selection;
          revision.changes = changes;
          if (edit.requiredChecks?.length) {
            const accepted = new Map(revision.requiredChecks?.map(r => [r.requirementId, r]));
            for (const r of edit.requiredChecks) accepted.set(r.requirementId, r);
            revision.requiredChecks = [...accepted.values()];
          }
          const snapshot = { design: next.design, gaps: next.gaps, suggestions: internal.suggestions };
          this.db.prepare('UPDATE revisions SET snapshot=? WHERE session_id=? AND seq=?').run(JSON.stringify(snapshot),state.id,index);
        }
        next.revisions[index-1] = { ...next.revisions[index-1], status };
        this.db.prepare('UPDATE revisions SET revision=? WHERE session_id=? AND seq=?').run(JSON.stringify(revision),state.id,index);
      } else if (!parent || changes.length || edit.selection || requirementsChanged || forceRevision || proposal) {
        const id = `r${seq + 1}`;
        const summary: RevisionSummary = { id, parent, author: edit.author, reason: edit.reason, status: proposal ? 'proposed' : 'applied', at: new Date().toISOString(), ...(jobId && { buildJobId: jobId }) };
        next.revisions.push(summary);
        this.insertRevision(next, internal, seq + 1, { ...summary, changes, selection: edit.selection, substitution: proposal?.substitution, ...(requiredChecks.length && { requiredChecks }) });
        if (proposal) Object.assign(next, proposal.live, { revisions: next.revisions });
        else next.head = id;
      } else if (jobId && previous) {
        const index = Number(parent!.slice(1));
        next.revisions[index-1] = { ...next.revisions[index-1], buildJobId: jobId };
        this.db.prepare("UPDATE revisions SET revision=? WHERE session_id=? AND seq=?").run(JSON.stringify({ ...previous.revision, buildJobId: jobId }), state.id, index);
      }
      if (next.head !== parent && next.build?.signOff) next.build = { ...next.build, signOff: undefined };
      if (jobId) {
        next.build = { ...next.build!, revisionId: next.head! };
        this.db.prepare("INSERT INTO builds(job_id,session_id,revision_id) VALUES (?,?,?) ON CONFLICT(job_id) DO NOTHING").run(jobId, state.id, next.head);
        if (this.buildRevision(jobId) !== next.head || this.buildSession(jobId) !== state.id) throw new Error("job already belongs to another revision");
      }
      this.write(next, internal, messages, parent);
      this.db.exec("COMMIT");
      Object.assign(state, next);
    } catch (err) {
      this.db.exec("ROLLBACK");
      throw err;
    }
  }

  save(state: SessionState, internal: Internal, messages: AgentMessage[]) {
    this.write(state, internal, messages);
  }

  private write(state: SessionState, internal: Internal, messages: AgentMessage[], expectedHead = state.head) {
    const t = new Date().toISOString();
    const result = this.db
      .prepare(
        `INSERT INTO sessions (id, prompt, phase, state, internal, messages, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
         ON CONFLICT(id) DO UPDATE SET phase = excluded.phase, state = excluded.state, internal = excluded.internal,
           messages = excluded.messages, updated_at = excluded.updated_at
           WHERE json_extract(sessions.state,'$.head') IS ? AND coalesce(json_extract(sessions.state,'$.version'),0) = ?`,
      )
      .run(state.id, state.prompt, state.phase, JSON.stringify({ ...state, version: (state.version ?? 0) + 1 }), JSON.stringify(internal), JSON.stringify(messages), t, t, expectedHead, state.version ?? 0);
    if (!result.changes) throw new StaleRevision("base revision is no longer head");
    state.version = (state.version ?? 0) + 1;
  }

  load(id: string, knownVersion = -1): StoredSession | undefined {
    const row = this.db.prepare("SELECT state, internal, messages FROM sessions WHERE id = ? AND coalesce(json_extract(state,'$.version'),0) != ?").get(id, knownVersion) as any;
    if (!row) return undefined;
    return { state: { images: [], comments: [], ...JSON.parse(row.state), running: false }, internal: JSON.parse(row.internal), messages: JSON.parse(row.messages) };
  }

  list(): { id: string; prompt: string; phase: Phase; updatedAt: string }[] {
    return this.db.prepare("SELECT id, prompt, phase, updated_at AS updatedAt FROM sessions ORDER BY updated_at DESC").all() as any;
  }

  /** Writes the files first, then the rows in one transaction; returns the refs in upload order. */
  addImages(sessionId: string, images: CheckedImage[]): ImageRef[] {
    const dir = join(this.imageDir, sessionId);
    mkdirSync(dir, { recursive: true });
    const refs = images.map((img): ImageRef => {
      const ref: ImageRef = { id: randomUUID(), name: img.name, mime: img.mime, bytes: img.data.length, ...(img.role ? { role: img.role } : {}) };
      writeFileSync(join(dir, ref.id), img.data);
      return ref;
    });
    const t = new Date().toISOString();
    const start = this.images(sessionId).length;
    const insert = this.db.prepare("INSERT INTO images (id, session_id, seq, name, mime, bytes, role, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)");
    this.db.exec("BEGIN");
    try {
      refs.forEach((r, i) => insert.run(r.id, sessionId, start + i, r.name, r.mime, r.bytes, r.role ?? null, t));
      this.db.exec("COMMIT");
    } catch (err) {
      this.db.exec("ROLLBACK");
      throw err;
    }
    return refs;
  }

  images(sessionId: string): ImageRef[] {
    const rows = this.db.prepare("SELECT id, name, mime, bytes, role FROM images WHERE session_id = ? ORDER BY seq").all(sessionId) as any[];
    return rows.map((r) => ({ id: r.id, name: r.name, mime: r.mime, bytes: r.bytes, ...(r.role ? { role: r.role } : {}) }));
  }

  /** The image's metadata and bytes; the path is built only from ids read back from the database. */
  imageFile(sessionId: string, imageId: string): { ref: ImageRef; data: Buffer } | undefined {
    const ref = this.images(sessionId).find((r) => r.id === imageId);
    return ref && { ref, data: this.projectFile(sessionId, `images/${ref.id}`) ?? readFileSync(join(this.imageDir, sessionId, ref.id)) };
  }

  projectFile(id: string, path: string) {
    const row = this.db.prepare('SELECT data FROM project_files WHERE session_id=? AND path=?').get(id, path);
    return row && Buffer.from(row.data as Uint8Array);
  }

  jobs(id: string) {
    return this.db.prepare('SELECT job_id AS jobId,revision_id AS revisionId FROM builds WHERE session_id=? ORDER BY job_id').all(id) as {jobId: string; revisionId: string | null}[];
  }

  restoreProject({ state, internal, messages }: StoredSession, revisions: NonNullable<ReturnType<Store['revision']>>[], jobs: {jobId: string; revisionId: string | null; checks?: Check[]}[], files: Iterable<[string, Buffer]>) {
    const id = state.id;
    this.db.exec('BEGIN IMMEDIATE');
    try {
      if (this.load(id)) throw new Error('session already exists');
      this.write(state, internal, messages);
      revisions.forEach(({ revision, snapshot }, i) => this.db.prepare('INSERT INTO revisions VALUES (?,?,?,?)').run(id, i + 1, JSON.stringify(revision), JSON.stringify(snapshot)));
      for (const job of jobs) {
        this.db.prepare('INSERT INTO builds(job_id,session_id,revision_id) VALUES (?,?,?)').run(job.jobId, id, job.revisionId);
        if (job.checks) this.saveReviewedChecks(job.jobId, job.checks);
      }
      for (const [path, data] of files) this.db.prepare('INSERT INTO project_files VALUES (?,?,?)').run(id, path, data);
      state.images.forEach((r,i) => this.db.prepare('INSERT INTO images VALUES (?,?,?,?,?,?,?,?)').run(r.id,id,i,r.name,r.mime,r.bytes,r.role ?? null,new Date().toISOString()));
      this.db.exec('COMMIT');
    } catch (err) {
      this.db.exec('ROLLBACK');
      throw err;
    }
  }

  buildRevision(jobId: string): string | undefined {
    return this.db.prepare("SELECT revision_id FROM builds WHERE job_id=?").get(jobId)?.revision_id as string || undefined;
  }

  buildSession(jobId: string): string | undefined {
    return (this.db.prepare("SELECT session_id FROM builds WHERE job_id = ?").get(jobId) as any)?.session_id;
  }

  saveReviewedChecks(jobId: string, checks: Check[]) {
    this.db.prepare("INSERT OR REPLACE INTO reviewed_checks VALUES (?, ?)").run(jobId, JSON.stringify(checks));
  }

  reviewedChecks(jobId: string): Check[] | undefined {
    const row = this.db.prepare("SELECT checks FROM reviewed_checks WHERE job_id = ?").get(jobId);
    return row && JSON.parse(String(row.checks));
  }
}
