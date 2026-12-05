// SQLite persistence (node:sqlite): session state, harness bookkeeping, and the agent transcript.
// Session images are files under <dir of the database>/images/<sessionId>/, with their metadata here.
import { randomUUID } from "node:crypto";
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { DatabaseSync } from "node:sqlite";
import type { AgentMessage } from "@earendil-works/pi-agent-core";
import type { Check, CheckedImage, ImageRef, Phase, SessionState } from "../../../contract/api.ts";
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
      CREATE TABLE IF NOT EXISTS sessions (
        id TEXT PRIMARY KEY, prompt TEXT NOT NULL, phase TEXT NOT NULL,
        state TEXT NOT NULL, internal TEXT NOT NULL, messages TEXT NOT NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS builds (job_id TEXT PRIMARY KEY, session_id TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS reviewed_checks (job_id TEXT PRIMARY KEY, checks TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS images (
        id TEXT PRIMARY KEY, session_id TEXT NOT NULL, seq INTEGER NOT NULL, name TEXT NOT NULL, mime TEXT NOT NULL,
        bytes INTEGER NOT NULL, role TEXT, created_at TEXT NOT NULL);`);
  }

  save(state: SessionState, internal: Internal, messages: AgentMessage[]) {
    const t = new Date().toISOString();
    this.db
      .prepare(
        `INSERT INTO sessions (id, prompt, phase, state, internal, messages, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
         ON CONFLICT(id) DO UPDATE SET phase = excluded.phase, state = excluded.state, internal = excluded.internal,
           messages = excluded.messages, updated_at = excluded.updated_at`,
      )
      .run(state.id, state.prompt, state.phase, JSON.stringify(state), JSON.stringify(internal), JSON.stringify(messages), t, t);
  }

  load(id: string): StoredSession | undefined {
    const row = this.db.prepare("SELECT state, internal, messages FROM sessions WHERE id = ?").get(id) as any;
    if (!row) return undefined;
    return { state: { images: [], ...JSON.parse(row.state), running: false }, internal: JSON.parse(row.internal), messages: JSON.parse(row.messages) };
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
    return ref && { ref, data: readFileSync(join(this.imageDir, sessionId, ref.id)) };
  }

  saveBuild(jobId: string, sessionId: string) {
    this.db.prepare("INSERT OR REPLACE INTO builds (job_id, session_id) VALUES (?, ?)").run(jobId, sessionId);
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
