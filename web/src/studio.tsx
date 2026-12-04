import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import type { SessionState } from "@contract/api";
import { api, useSession } from "./api";
import { Sketch } from "./components/Sketch";
import { Viewer } from "./components/Viewer";
import { ASSEMBLY } from "./components/AssemblyTree";
import { PrefsProvider } from "./prefs";
import { flatInstances } from "./tree";
import "./styles.css";
import "./studio.css";

const id = new URLSearchParams(location.search).get("session");
const classic = id ? `/#/s/${encodeURIComponent(id)}` : "/";

interface Native {
  default(): Promise<unknown>;
  start(dispatch: (action: string) => void): void;
  snapshot(json: string): void;
}

function Studio({ state, connection }: { state?: SessionState; connection: string }) {
  const [native, setNative] = useState<Native>();
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const locked = useRef(false);
  const [selected, select] = useState(ASSEMBLY);
  const [hovered, hover] = useState<string | null>(null);
  const current = useRef(state);
  current.current = state;
  useEffect(() => {
    const dispatch = async (raw: string) => {
      if (locked.current || current.current?.running) return;
      locked.current = true;
      setPending(true);
      setError("");
      try {
        const [action, a, b, c] = JSON.parse(raw) as string[];
        if (action === "create") {
          const session = await api.create(a);
          location.assign(`?session=${encodeURIComponent(session.id)}`);
        } else if (id && action === "answer") await api.answers(id, { answers: [{ questionId: a, value: b }] });
        else if (id && action === "build") await api.build(id);
        else if (id && action === "param") {
          const param = current.current?.design?.parts.find(p => p.id === a)?.params.find(p => p.name === b);
          const value = param?.unit || typeof param?.value === "number" ? Number(c) : c;
          if (typeof value === "number" && !Number.isFinite(value)) throw new Error("Enter a finite number for this dimension.");
          await api.param(id, { partId: a, name: b, value });
        }
      } catch (e) { setError(String(e)); }
      finally { locked.current = false; setPending(false); }
    };
    const path = new URL("/controls/controls.js", location.href).href;
    (async () => {
      const module: Native = await import(/* @vite-ignore */ path);
      await module.default();
      module.start(dispatch);
      setNative(module);
    })().catch(e => setError(`The CPUI controls could not start. ${String(e)}`));
  }, []);
  useEffect(() => {
    native?.snapshot(JSON.stringify({ id, prompt: state?.prompt, running: state?.running, pending, design: state?.design, questions: state?.questions, gaps: state?.gaps, build: state?.build }));
  }, [native, state, pending]);

  const design = state?.design;
  const build = state?.build;
  const part = design?.parts.length === 1 ? design.parts[0] : undefined;
  const stamp = part?.params.find(p => p.name === "size")?.value ?? (design ? `${design.parts.length} ${part ? "PART" : "PARTS"}` : "CAD");
  const checks = build?.checks ?? [];
  const passed = checks.filter(c => c.status === "pass").length;
  const warnings = checks.filter(c => c.status === "warn").length;
  const failures = checks.length - passed - warnings;
  return <div className="studio-shell">
    <header><strong>FORGESPEC</strong><small>CAD STUDIO</small><nav><a href="/studio/">New brief</a><a href={classic}>Full workbench ↗</a></nav></header>
    <main><aside><div className="studio-identity"><small>01 / {part?.family.replaceAll("_", " ") ?? (design ? "Assembly" : "Design brief")}</small><strong>{stamp}</strong><h1>{part?.name ?? design?.name.replaceAll("_", " ") ?? "New design"}</h1>{part?.standard && <small>{part.standard.standard} · {part.standard.designation}</small>}</div>
      {(error || state?.error) && <p role="alert">{error || state?.error}</p>}
      {!native && !error && <p>Starting controls…</p>}
      <canvas id="controls" aria-label="Design controls" />
    </aside><section><div className="studio-bar">VIEW /</div>
      <div className="studio-view"><Viewer studio glbUrl={build?.artifacts.glb ?? null} drawingUrl={build?.artifacts.drawing ?? null}
        instanceIds={design ? flatInstances(design).map(i => i.id) : []} selected={selected} onSelect={select} hovered={hovered} onHover={hover}
        bboxMm={build?.bboxMm} busy={Boolean(state?.running && state.phase === "build")} sketch={<Sketch design={design ?? null} />} /></div>
      <div className="studio-files"><b>Exports</b>{build ? Object.entries(build.artifacts).map(([name, url]) => <a key={name} href={url} download>{name.toUpperCase()}</a>) : <span>Available after build</span>}</div>
    </section></main><footer role="status"><b>{state?.phase ?? "Draft"}</b><span>{state?.running || pending ? "Working…" : connection}</span>{checks.length > 0 && <span className="check-dots" aria-hidden>{checks.slice(0, 12).map(c => <i key={c.id} data-status={c.status} />)}</span>}<span className="check-count">{checks.length ? `${String(passed).padStart(2, "0")} / ${String(checks.length).padStart(2, "0")} passed` : "Not checked"}{warnings > 0 && ` · ${warnings} warn`}{failures > 0 && ` · ${failures} failed`}</span><small>UNITS / mm</small></footer>
  </div>;
}

function Session({ id }: { id: string }) {
  const session = useSession(id);
  if (session.error) return <p role="alert">{session.error.message} · <a href="/studio/">Start a new brief</a></p>;
  if (!session.data) return <p>Opening session…</p>;
  return <Studio state={session.data} connection={session.connection === "open" ? "Live" : "Connecting…"} />;
}

createRoot(document.getElementById("root")!).render(<QueryClientProvider client={new QueryClient()}><PrefsProvider>{id ? <Session id={id} /> : <Studio connection="Ready" />}</PrefsProvider></QueryClientProvider>);
