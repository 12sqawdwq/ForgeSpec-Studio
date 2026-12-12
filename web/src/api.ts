import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import type { Gap, ImageUpload, Revision, SessionEvent, SessionState } from "@contract/api";

export class ApiError extends Error {
  constructor(
    public status: number,
    public body: unknown,
  ) {
    super(typeof body === "object" && body && "error" in body ? String((body as { error: unknown }).error) : `HTTP ${status}`);
  }
}

async function request<T>(path: string, init?: RequestInit & { json?: unknown }): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    method: init?.method ?? (init?.json !== undefined ? "POST" : "GET"),
    headers: init?.json !== undefined ? { "content-type": "application/json" } : undefined,
    body: init?.json !== undefined ? JSON.stringify(init.json) : undefined,
  });
  const text = await res.text();
  let body: unknown = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    body = { error: text };
  }
  if (!res.ok) throw new ApiError(res.status, body);
  return body as T;
}

export interface SessionSummary {
  id: string;
  prompt: string;
  phase: SessionState["phase"];
  updatedAt: string;
}

export const api = {
  health: () => request<{ ok: boolean; model: string }>("/health"),
  sessions: () => request<{ sessions: SessionSummary[] }>("/sessions"),
  session: (id: string) => request<SessionState>(`/sessions/${id}`),
  revision: (id: string, rev: string) => request<Revision>(`/sessions/${id}/revisions/${rev}`),
  decide: (id: string, rev: string, decision: "accept" | "reject") =>
    request<SessionState>(`/sessions/${id}/proposals/${rev}/${decision}`, { json: { author: "user" } }),
  create: (prompt: string, images: ImageUpload[] = []) => request<SessionState>("/sessions", { json: images.length ? { prompt, images } : { prompt } }),
  addImages: (id: string, body: { images: ImageUpload[]; text?: string }) => request<unknown>(`/sessions/${id}/images`, { json: body }),
  answers: (id: string, body: { answers: { questionId: string; value: string; note?: string }[]; acceptRecommended?: boolean }) =>
    request<unknown>(`/sessions/${id}/answers`, { json: body }),
  message: (id: string, text: string) => request<unknown>(`/sessions/${id}/messages`, { json: { text } }),
  param: (id: string, body: { partId: string; name: string; value: number | string }) =>
    request<unknown>(`/sessions/${id}/params`, { json: body }),
  build: (id: string) => request<unknown>(`/sessions/${id}/build`, { method: "POST" }),
};

export const imageUrl = (sessionId: string, imageId: string) => `/api/sessions/${sessionId}/images/${imageId}`;

export function buildRejectedGaps(err: unknown): Gap[] | null {
  if (err instanceof ApiError && err.status === 409 && err.body && typeof err.body === "object" && "gaps" in err.body) {
    return (err.body as { gaps: Gap[] }).gaps;
  }
  return null;
}

export const sessionKey = (id: string) => ["session", id] as const;

export function useHealth() {
  return useQuery({ queryKey: ["health"], queryFn: api.health, refetchInterval: 30_000, retry: false });
}

export function useSessions() {
  return useQuery({ queryKey: ["sessions"], queryFn: api.sessions, refetchInterval: 15_000 });
}

export type Connection = "connecting" | "open" | "error";

export interface LiveTool {
  name: string;
  status: "start" | "end";
  summary?: string;
  at: number;
}

// Subscribes to the session SSE stream. "state" snapshots go straight into the query cache;
// text_delta and tool events are kept as a live layer until the next snapshot covers them.
export function useSession(id: string) {
  const qc = useQueryClient();
  const [connection, setConnection] = useState<Connection>("connecting");
  const [liveText, setLiveText] = useState("");
  const [liveTools, setLiveTools] = useState<LiveTool[]>([]);
  const transcriptLen = useRef(0);

  const query = useQuery({
    queryKey: sessionKey(id),
    queryFn: () => api.session(id),
    // Poll only while the stream is down.
    refetchInterval: connection === "error" ? 3000 : false,
    retry: (count, err) => !(err instanceof ApiError && err.status === 404) && count < 2,
  });

  useEffect(() => {
    setConnection("connecting");
    setLiveText("");
    setLiveTools([]);
    transcriptLen.current = 0;
    const es = new EventSource(`/api/sessions/${id}/events`);
    es.onopen = () => setConnection("open");
    es.onerror = () => setConnection(es.readyState === EventSource.CLOSED ? "error" : "connecting");
    es.onmessage = (msg) => {
      let ev: SessionEvent;
      try {
        ev = JSON.parse(msg.data);
      } catch {
        return;
      }
      if (ev.type === "state") {
        setConnection("open");
        const prev = qc.getQueryData<SessionState>(sessionKey(id));
        // A GET already in flight can still resolve with the pre-build snapshot.
        void qc.cancelQueries({ queryKey: sessionKey(id), exact: true });
        qc.setQueryData(sessionKey(id), ev.state);
        if (prev?.phase !== ev.state.phase) qc.invalidateQueries({ queryKey: ["sessions"] });
        const len = ev.state.transcript.length;
        if (len > transcriptLen.current) {
          const added = ev.state.transcript.slice(transcriptLen.current);
          if (added.some((e) => e.role === "assistant")) setLiveText("");
          if (added.some((e) => e.role === "tool")) setLiveTools((tools) => tools.filter((t) => t.status === "start"));
        }
        transcriptLen.current = len;
        if (!ev.state.running) setLiveTools([]);
      } else if (ev.type === "text_delta") {
        setLiveText((t) => t + ev.delta);
      } else if (ev.type === "tool") {
        setLiveTools((tools) => {
          if (ev.status === "start") return [...tools, { name: ev.name, status: "start", at: Date.now() }];
          const idx = tools.findLastIndex((t) => t.name === ev.name && t.status === "start");
          const next = { name: ev.name, status: "end" as const, summary: ev.summary, at: Date.now() };
          if (idx < 0) return [...tools, next];
          return tools.map((t, i) => (i === idx ? next : t));
        });
      }
    };
    return () => es.close();
  }, [id, qc]);

  return { ...query, connection, liveText, liveTools };
}

export function useSessionActions(id: string) {
  const qc = useQueryClient();
  const invalidate = () => qc.invalidateQueries({ queryKey: sessionKey(id) });
  const optimisticRunning = () =>
    qc.setQueryData<SessionState>(sessionKey(id), (s) => (s ? { ...s, running: true } : s));
  return {
    decide: useMutation({
      mutationFn: ({ rev, decision }: { rev: string; decision: "accept" | "reject" }) => api.decide(id, rev, decision),
      onSettled: invalidate,
    }),
    answers: useMutation({
      mutationFn: (body: Parameters<typeof api.answers>[1]) => api.answers(id, body),
      onError: invalidate,
    }),
    message: useMutation({ mutationFn: (text: string) => api.message(id, text), onSuccess: optimisticRunning }),
    // No optimistic `running`: without text the harness finishes before it answers 202, so the
    // final snapshot can arrive first and would be overwritten. Its own snapshots mark the run.
    addImages: useMutation({ mutationFn: (body: Parameters<typeof api.addImages>[1]) => api.addImages(id, body) }),
    param: useMutation({
      mutationFn: (body: Parameters<typeof api.param>[1]) => api.param(id, body),
      // A synchronous edit can emit its idle snapshot before the HTTP response.
      onSettled: invalidate,
    }),
    build: useMutation({ mutationFn: () => api.build(id), onSuccess: optimisticRunning, onError: invalidate }),
  };
}
