import { ArrowLeft, Hammer, TriangleAlert } from "lucide-react";
import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, buildRejectedGaps, useSession, useSessionActions } from "../api";
import { navigate } from "../App";
import { usePrefs } from "../prefs";
import { Activity } from "./Activity";
import { flatInstances } from "../tree";
import { ASSEMBLY, AssemblyTree } from "./AssemblyTree";
import { ChecksPanel, Downloads } from "./Checks";
import { ModelBadge, TopBar } from "./Header";
import { ParamPanel } from "./ParamPanel";
import { Questions } from "./Questions";
import { Sketch } from "./Sketch";
import { Stepper } from "./Stepper";
import { Spinner, Tip, toast } from "./ui";

// three.js is large; load it only when a workbench opens.
const Viewer = lazy(() => import("./Viewer").then((m) => ({ default: m.Viewer })));

export function Workbench({ sessionId }: { sessionId: string }) {
  const { t } = usePrefs();
  const session = useSession(sessionId);
  const actions = useSessionActions(sessionId);
  const state = session.data;
  const [selected, setSelected] = useState<string | null>(null);
  const [hovered, setHovered] = useState<string | null>(null);
  const [savingKey, setSavingKey] = useState<string | null>(null);

  const design = state?.design ?? null;
  const flat = useMemo(() => (design ? flatInstances(design) : []), [design]);
  const instanceIds = useMemo(() => flat.map((i) => i.id), [flat]);

  // Default to the first custom part once the design appears; drop selections that vanished.
  useEffect(() => {
    if (!design) return;
    if (selected === null || (selected !== ASSEMBLY && !instanceIds.includes(selected))) {
      const custom = flat.find((i) => design.parts.find((p) => p.id === i.partId)?.kind === "custom");
      setSelected(custom?.id ?? ASSEMBLY);
    }
  }, [design, flat, instanceIds, selected]);

  useEffect(() => {
    if (state && !state.running) setSavingKey(null);
  }, [state]);

  const select = useCallback((id: string) => setSelected(id), []);
  const selectPart = useCallback(
    (partId: string) => {
      const inst = flat.find((i) => i.partId === partId);
      if (inst) setSelected(inst.id);
    },
    [flat],
  );

  if (session.isPending) {
    return (
      <div className="wb">
        <TopBar />
        <div className="wb-loading">
          <Spinner size={18} />
        </div>
      </div>
    );
  }
  if (!state) {
    const missing = session.error instanceof ApiError && session.error.status === 404;
    return (
      <div className="wb">
        <TopBar />
        <div className="wb-fatal" role="alert">
          <TriangleAlert size={22} aria-hidden />
          <h2>{missing ? t.sessionMissing : t.sessionError}</h2>
          {!missing && <p className="muted mono">{session.error?.message}</p>}
          <div className="row">
            {!missing && (
              <button type="button" className="btn" onClick={() => session.refetch()}>
                {t.retry}
              </button>
            )}
            <button type="button" className="btn btn-primary" onClick={() => navigate(null)}>
              <ArrowLeft size={14} aria-hidden /> {t.backHome}
            </button>
          </div>
        </div>
      </div>
    );
  }

  const requiredGaps = state.gaps.filter((g) => g.required);
  const missingByPart: Record<string, number> = {};
  for (const g of requiredGaps) if (g.partId) missingByPart[g.partId] = (missingByPart[g.partId] ?? 0) + 1;
  const sel = selected ?? ASSEMBLY;
  const activeTool = [...session.liveTools].reverse().find((x) => x.status === "start")?.name;
  const busy = state.running && (state.phase === "build" || state.phase === "check");
  const buildReason = state.running
    ? t.buildRunning
    : !design
      ? t.buildNoDesign
      : requiredGaps.length
        ? t.buildBlocked(requiredGaps.length)
        : null;

  const goToQuestion = (qid: string) => {
    const el = document.getElementById(`q-${qid}`);
    el?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    el?.classList.remove("flash");
    void el?.offsetWidth;
    el?.classList.add("flash");
    el?.querySelector<HTMLButtonElement>(".opt")?.focus({ preventScroll: true });
  };

  return (
    <div className="wb" data-phase={state.phase} data-running={state.running}>
      <TopBar>
        <div className="brief" title={state.prompt}>
          <span className="brief-label">{t.briefLabel}</span>
          <span className="brief-text">{state.prompt}</span>
        </div>
        <ModelBadge model={state.model} />
        <span className={`chip conn conn-${session.connection}`} title="SSE">
          <span className={`dot dot-${session.connection === "open" ? "ok" : session.connection === "error" ? "err" : "pending"}`} aria-hidden />
          {session.connection === "open" ? t.live : t.reconnecting}
        </span>
        <Tip tip={buildReason}>
          <button
            type="button"
            className={`btn btn-primary btn-build ${state.running ? "prism-rim" : ""}`}
            disabled={Boolean(buildReason) || actions.build.isPending}
            onClick={() =>
              actions.build.mutate(undefined, {
                onError: (err) => toast(buildRejectedGaps(err) ? t.buildRejected : `${t.requestFailed}: ${err.message}`),
              })
            }
          >
            {state.running ? <Spinner size={14} /> : <Hammer size={14} aria-hidden />}
            {state.running ? t.building : state.build ? t.rebuild : t.build}
          </button>
        </Tip>
      </TopBar>

      <Stepper state={state} activeTool={activeTool} />

      {state.phase === "error" && (
        <div className="error-banner" role="alert">
          <TriangleAlert size={16} aria-hidden />
          <span>{state.error ?? t.sessionError}</span>
        </div>
      )}

      <div className="wb-grid">
        <aside className="area-tree">
          <AssemblyTree design={design} selected={sel} hovered={hovered} onSelect={select} onHover={setHovered} missingByPart={missingByPart} />
        </aside>

        <section className="area-center">
          <div className="panel viewer-panel">
            <Suspense fallback={<div className="viewer viewer-loading" />}>
              <Viewer
                glbUrl={state.build?.artifacts.glb ?? null}
                busy={busy}
                instanceIds={instanceIds}
                selected={sel}
                hovered={hovered}
                onSelect={select}
                onHover={setHovered}
                sketch={<Sketch design={design} />}
                bboxMm={state.build?.bboxMm}
                drawingUrl={state.build?.artifacts.drawing ?? null}
              />
            </Suspense>
          </div>
          <Questions
            key={state.questions.map((q) => q.id).join()}
            questions={state.questions}
            design={design}
            running={state.running}
            submitting={actions.answers.isPending}
            hasRequiredGaps={requiredGaps.length > 0}
            built={state.build !== null}
            onFocusPart={selectPart}
            onSubmit={(body) => actions.answers.mutate(body, { onError: (err) => toast(`${t.requestFailed}: ${err.message}`) })}
          />
        </section>

        <aside className="area-side">
          <ParamPanel
            design={design}
            selected={sel}
            gaps={state.gaps}
            questions={state.questions}
            running={state.running}
            savingKey={savingKey}
            onSelect={select}
            onGoToQuestion={goToQuestion}
            onEdit={(partId, name, value) => {
              setSavingKey(`${partId}:${name}`);
              actions.param.mutate(
                { partId, name, value },
                {
                  onError: (err) => {
                    setSavingKey(null);
                    toast(`${t.requestFailed}: ${err.message}`);
                  },
                },
              );
            }}
          />
          <ChecksPanel build={state.build} design={design} checking={busy} onSelectPart={selectPart} />
          <Downloads build={state.build} />
        </aside>
      </div>

      <Activity
        transcript={state.transcript}
        liveText={session.liveText}
        liveTools={session.liveTools}
        running={state.running}
        sending={actions.message.isPending}
        onSend={(text) => actions.message.mutate(text, { onError: (err) => toast(`${t.requestFailed}: ${err.message}`) })}
      />
    </div>
  );
}
