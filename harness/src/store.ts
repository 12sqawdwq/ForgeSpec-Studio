// SQLite persistence (node:sqlite): session state, harness bookkeeping, and the agent transcript.
import { mkdirSync } from "node:fs";
import { dirname } from "node:path";
import { DatabaseSync } from "node:sqlite";
import type { AgentMessage } from "@earendil-works/pi-agent-core";
import type { Phase, SessionState } from "../../contract/api.ts";
import type { Internal } from "./loop.ts";

export interface StoredSession {
  state: SessionState;
  internal: Internal;
  messages: AgentMessage[];
}

export class Store {
  private db: DatabaseSync;

  constructor(path: string) {
    if (path !== ":memory:") mkdirSync(dirname(path), { recursive: true });
    this.db = new DatabaseSync(path);
    this.db.exec(`
      CREATE TABLE IF NOT EXISTS sessions (
        id TEXT PRIMARY KEY, prompt TEXT NOT NULL, phase TEXT NOT NULL,
        state TEXT NOT NULL, internal TEXT NOT NULL, messages TEXT NOT NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS builds (job_id TEXT PRIMARY KEY, session_id TEXT NOT NULL);`);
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
    return { state: { ...JSON.parse(row.state), running: false }, internal: JSON.parse(row.internal), messages: JSON.parse(row.messages) };
  }

  list(): { id: string; prompt: string; phase: Phase; updatedAt: string }[] {
    return this.db.prepare("SELECT id, prompt, phase, updated_at AS updatedAt FROM sessions ORDER BY updated_at DESC").all() as any;
  }

  saveBuild(jobId: string, sessionId: string) {
    this.db.prepare("INSERT OR REPLACE INTO builds (job_id, session_id) VALUES (?, ?)").run(jobId, sessionId);
  }

  buildSession(jobId: string): string | undefined {
    return (this.db.prepare("SELECT session_id FROM builds WHERE job_id = ?").get(jobId) as any)?.session_id;
  }
}
