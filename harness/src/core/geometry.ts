// HTTP client for the internal geometry service (geometry/forgespec_geo/server.py).
import { spawn } from "node:child_process";
import { join, resolve } from "node:path";
import { createInterface } from "node:readline";
import type { SelectionEvidence } from "../../../contract/api.ts";
import type { AcceptanceProbe, BuildResult, Check, DesignSpec, FeatureEdgeCheck, Gap, ImageObservation, ImageRef, Question, ScaleCheck } from "../../../contract/api.ts";

/** Start an owned service on a free loopback port. The caller must close it on shutdown. */
export async function startGeometry() {
  const cwd = resolve(import.meta.dirname, "../../../geometry");
  const child = spawn(join(cwd, ".venv/bin/uvicorn"), ["forgespec_geo.server:app", "--host", "127.0.0.1", "--port", "0", "--no-use-colors", "--log-level", "info"], { cwd, stdio: ["ignore", "ignore", "pipe"] });
  const lines = createInterface({ input: child.stderr });
  const closed = new Promise<void>((done) => child.once("close", () => done()));
  const close = () => { child.kill(); return closed; };
  const ready = Promise.withResolvers<GeometryClient>();
  child.once("error", ready.reject);
  closed.then(() => ready.reject(new Error("geometry exited before startup")));
  const timeout = setTimeout(() => ready.reject(new Error("geometry startup timed out")), 60_000);
  lines.on("line", (line: string) => {
    const url = /Uvicorn running on (http:\/\/127\.0\.0\.1:\d+)/.exec(line)?.[1];
    if (url) ready.resolve(new GeometryClient(url));
    else console.error(line);
  });
  try {
    return { geo: await ready.promise, close };
  } catch (err) {
    await close();
    throw err;
  } finally {
    clearTimeout(timeout);
  }
}

export interface Analysis {
  requiredChecks?: { requirementId: string; checkId: string | null }[];
  catalogChoice?: { id: string; value: string };
  selection?: Omit<SelectionEvidence, "chosen" | "confirmedSubstitution"> & {
    chosen: SelectionEvidence["chosen"] | null;
    confirmedSubstitution?: { original: unknown; accepted: unknown };
  };
  design: DesignSpec;
  gaps: Gap[];
  questions: Question[]; // suggested questions for required gaps, with recommended options
  errors: string[];
  warnings: string[];
  ready: boolean;
}

export interface BuildOut {
  ok: boolean;
  jobId?: string;
  bboxMm?: [number, number, number];
  gaps?: Gap[];
  errors?: string[];
  notes?: string[];
  design?: DesignSpec;
}

export class GeometryClient {
  readonly baseUrl: string;
  constructor(baseUrl: string) {
    this.baseUrl = baseUrl.replace(/\/$/, "");
  }

  private async call<T>(path: string, init?: RequestInit, allow: number[] = []): Promise<T> {
    const res = await fetch(this.baseUrl + path, {
      ...init,
      headers: { "content-type": "application/json", ...(init?.headers ?? {}) },
    });
    if (!res.ok && !allow.includes(res.status)) {
      throw new Error(`geometry ${path} -> ${res.status}: ${(await res.text()).slice(0, 300)}`);
    }
    return (await res.json()) as T;
  }

  health() {
    return this.call<{ ok: boolean }>("/health");
  }
  standards(query: string, standard?: string, limit = 5) {
    const q = new URLSearchParams({ query, limit: String(limit), ...(standard ? { standard } : {}) });
    return this.call<{ results: unknown[] }>(`/standards?${q}`);
  }
  families() {
    return this.call<{ families: unknown[] }>("/families");
  }
  candidates({ query = "", standard, designation, interfaces = [], limit = 10 }: {
    query?: string; standard?: string; designation?: string; interfaces?: string[]; limit?: number;
  }) {
    const q = new URLSearchParams({ query, limit: String(limit) });
    if (standard) q.set("standard", standard);
    if (designation) q.set("designation", designation);
    for (const port of interfaces) q.append("interfaces", port);
    return this.call<{ exact: unknown[]; approximate: unknown[]; total: number; truncated: boolean }>(`/candidates?${q}`);
  }
  analyze(design: unknown, images?: ImageRef[], affectedPartIds?: string[], brief?: string, choice?: { id: string; value: string }, slideOffset?: number) {
    return this.call<Analysis>("/analyze", { method: "POST", body: JSON.stringify({ design, images, affectedPartIds, brief, choice, slideOffset }) });
  }
  // The service runs one build or check at a time. Queue them here, so a request is only sent when the
  // service is free and never waits in its queue past fetch's 5-minute response timeout.
  private heavy: Promise<unknown> = Promise.resolve();
  private serial<T>(run: () => Promise<T>): Promise<T> {
    const next = this.heavy.then(run, run);
    this.heavy = next.catch(() => undefined);
    return next;
  }
  build(design: DesignSpec) {
    return this.serial(() => this.call<BuildOut>("/build", { method: "POST", body: JSON.stringify({ design }) }, [409]));
  }
  check(jobId: string) {
    return this.serial(() => this.call<{ checks: Check[] }>("/check", { method: "POST", body: JSON.stringify({ jobId }) }));
  }
  measure(jobId: string, probes: AcceptanceProbe[]) {
    return this.serial(() => this.call<{ evidence: NonNullable<BuildResult["acceptanceEvidence"]>["evidence"] }>(
      `/jobs/${encodeURIComponent(jobId)}/measure`, { method: "POST", body: JSON.stringify({ probes }) }));
  }
  inputView(jobId: string, camera: { azimuth: number; elevation: number; roll: number }, alpha_input?: string) {
    return this.serial(() => this.call<{ png: string; silhouette: { iou: number; inputHoles: number; renderHoles: number } | null }>(
      `/jobs/${encodeURIComponent(jobId)}/input-view`, { method: "POST", body: JSON.stringify({ ...camera, alpha_input }) }));
  }
  /** Pixel check of each photographed ruler against the original image; one entry per scale reference. */
  verifyScale(image: Uint8Array, observation: ImageObservation) {
    return this.call<{ checks: (ScaleCheck | null)[]; edges: (FeatureEdgeCheck | null)[] }>("/scale/verify", { method: "POST", body: JSON.stringify({ image: Buffer.from(image).toString("base64"), observation }) });
  }
  file(jobId: string, name: string) {
    return fetch(`${this.baseUrl}/jobs/${encodeURIComponent(jobId)}/files/${encodeURIComponent(name)}`);
  }
}
